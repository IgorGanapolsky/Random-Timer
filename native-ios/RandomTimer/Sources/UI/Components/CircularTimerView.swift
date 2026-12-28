import SwiftUI

/// Circular progress timer view with glow effects.
/// Uses TimelineView for frame-accurate Canvas redraw with animation timing
/// matched to Android's Compose Animatable durations.
struct CircularTimerView: View {
    let progress: Double
    let status: TimerStatus
    var isHiddenMode: Bool = false
    var rangeText: String = "" // e.g., "30s - 2m"
    var restText: String? // Time left in a rest, e.g. "00:45". Shown instead of the range.
    var shrinksToFit: Bool = false // On a short phone the ring gives way, so the buttons stay on screen.

    static let smallestSize: CGFloat = 220
    static let strokeWidth: CGFloat = 16
    static let glowInset: CGFloat = strokeWidth * 2.5
    /// Wider than the glow and half the line, so the text never touches the ring.
    static let textInset: CGFloat = 56
    @ScaledMetric(relativeTo: .title) private var timerSize: CGFloat = 320
    @ScaledMetric(relativeTo: .title) private var rangeTextSize: CGFloat = 32

    // Animation timing matched to Android CircularTimerAnimationConfig:
    // Android circle pulse: tween(1500ms, Reverse) = 1.5s one-way, 3.0s full cycle, 0.3→0.7
    // Android text breathing: tween(2000ms, Reverse) = 2.0s one-way, 4.0s full cycle, 1.0→0.85

    // Text breathing (uses withAnimation, not TimelineView)
    @State private var pulseOpacity: Double = 1.0
    // Track the animation start time so we can compute elapsed time
    @State private var animationStartDate: Date = .now

    private var isComplete: Bool {
        status == .alarm || status == .complete
    }

    private var isPaused: Bool {
        status == .paused
    }

    private var isResting: Bool {
        restText != nil
    }

    /// Whether all timer motion should freeze
    private var shouldPauseAnimations: Bool {
        isComplete || isPaused
    }

    var body: some View {
        // Cap at 60fps to match Android's typical display refresh and prevent
        // ProMotion 120Hz from making animations appear 2x faster perceptually.
        TimelineView(.animation(minimumInterval: 1.0 / 60.0, paused: shouldPauseAnimations)) { timeline in
            let elapsed = shouldPauseAnimations ? 0.0 : timeline.date.timeIntervalSince(animationStartDate)

            // Circle pulse: 5.0s full cycle on iOS (vs Android 3.0s).
            let pulseCycle = elapsed.truncatingRemainder(dividingBy: 5.0) / 5.0
            let pulseT = Self.computePulseT(pulseCycle)
            let ringColor = Self.ringColor(for: status, isResting: isResting)
            let ringAlpha = Self.ringAlpha(for: status, pulseT: pulseT)
            let sweep = Self.ringSweep(progress: progress, isResting: isResting)

            ZStack {
                Canvas { context, size in
                    let diameter = min(size.width, size.height)
                    let radius = diameter / 2
                    let strokePx = Self.strokeWidth
                    let center = CGPoint(x: size.width / 2, y: size.height / 2)
                    let arcRadius = radius - Self.glowInset

                    // A full ring during a round: no progress arc, because it would reveal elapsed time.
                    let trackRect = CGRect(
                        x: center.x - arcRadius,
                        y: center.y - arcRadius,
                        width: arcRadius * 2,
                        height: arcRadius * 2
                    )
                    let trackPath = Path { p in
                        p.addEllipse(in: trackRect)
                    }
                    let stroke = StrokeStyle(lineWidth: strokePx, lineCap: .round)
                    let litColor = GraphicsContext.Shading.color(ringColor.opacity(ringAlpha))
                    if isResting {
                        context.stroke(trackPath, with: .color(ringColor.opacity(0.22)), style: stroke)
                        let restPath = Path { p in
                            p.addArc(
                                center: center,
                                radius: arcRadius,
                                startAngle: .degrees(-90),
                                endAngle: .degrees(-90 + 360 * sweep),
                                clockwise: false
                            )
                        }
                        context.stroke(restPath, with: litColor, style: stroke)
                    } else {
                        context.stroke(trackPath, with: litColor, style: stroke)
                    }
                }

                // Center display (text overlay), kept inside the ring when it shrinks
                Group {
                    if isComplete {
                        Text("Complete!")
                            .font(.system(size: min(rangeTextSize, 40), weight: .bold, design: .rounded))
                            .foregroundColor(.accentText)
                            .minimumScaleFactor(0.7)
                    } else if !rangeText.isEmpty {
                        VStack(spacing: 4) {
                            Text(restText == nil ? "Range" : "Next round in")
                                .font(.subheadline)
                                .foregroundColor(isPaused ? .textSecondary : .textMuted)
                            Text(restText ?? rangeText)
                                .font(.system(size: min(rangeTextSize, 40), weight: .bold, design: .rounded))
                                .foregroundColor(.textPrimary)
                                .opacity(pulseOpacity)
                                .minimumScaleFactor(0.7)
                        }
                    } else {
                        Text("...")
                            .font(.system(size: min(rangeTextSize, 40), weight: .bold, design: .rounded))
                            .foregroundColor(.textPrimary)
                            .opacity(pulseOpacity)
                    }
                }
                .lineLimit(1)
                .padding(.horizontal, Self.textInset)
            }
        }
        .aspectRatio(1, contentMode: .fit)
        .frame(width: min(timerSize, 380))
        .frame(
            minHeight: shrinksToFit ? Self.smallestSize : min(timerSize, 380),
            idealHeight: min(timerSize, 380),
            maxHeight: min(timerSize, 380)
        )
        .onAppear {
            animationStartDate = .now
            if Self.shouldBreatheText(for: status) {
                startTextBreathing()
            }
        }
        .onChange(of: status) { _, newStatus in
            if Self.shouldResetTextBreathing(for: newStatus) {
                stopAnimations()
            } else if Self.shouldBreatheText(for: newStatus) {
                animationStartDate = .now
                startTextBreathing()
            }
        }
    }

    /// Compute pulse value for a given cycle fraction [0, 1).
    /// First half goes up with FastOutSlowIn easing, second half comes back down.
    /// Matches Android tween(1500ms, default easing, RepeatMode.Reverse).
    static func computePulseT(_ cycle: Double) -> Double {
        if cycle < 0.5 {
            return fastOutSlowIn(cycle * 2.0)
        } else {
            return 1.0 - fastOutSlowIn((cycle - 0.5) * 2.0)
        }
    }

    /// The ring says which phase you are in: round, rest, paused or alarm.
    /// Warning and danger look exactly like running, so the color never says that the alarm is close.
    static func ringColor(for status: TimerStatus, isResting: Bool) -> Color {
        switch status {
        case .running, .warning, .danger: isResting ? .timerWarning : .timerActive
        case .alarm, .complete: .timerComplete
        case .idle, .paused: .textSecondary
        }
    }

    /// A colored ring needs more light than a white one to be read from across a gym.
    static func ringAlpha(for status: TimerStatus, pulseT: Double) -> Double {
        switch status {
        case .alarm, .complete: 1
        case .paused: 0.75
        default: 0.6 + 0.4 * pulseT
        }
    }

    /// The part of the ring that is lit. It empties during a rest only: a round must not reveal its time.
    static func ringSweep(progress: Double, isResting: Bool) -> Double {
        isResting ? min(max(1 - progress, 0), 1) : 1
    }

    static func shouldBreatheText(for status: TimerStatus) -> Bool {
        status == .running || status == .warning || status == .danger
    }

    static func shouldResetTextBreathing(for status: TimerStatus) -> Bool {
        status == .paused || status == .alarm || status == .complete
    }

    /// Android FastOutSlowInEasing = CubicBezier(0.4, 0.0, 0.2, 1.0)
    static func fastOutSlowIn(_ t: Double) -> Double {
        let x1 = 0.4, y1 = 0.0, x2 = 0.2, y2 = 1.0
        var u = t
        for _ in 0..<8 {
            let bx = bezierComponent(u, p1: x1, p2: x2) - t
            let dbx = bezierComponentDerivative(u, p1: x1, p2: x2)
            if abs(dbx) < 1e-12 { break }
            u -= bx / dbx
            u = min(max(u, 0.0), 1.0)
        }
        return bezierComponent(u, p1: y1, p2: y2)
    }

    private static func bezierComponent(_ t: Double, p1: Double, p2: Double) -> Double {
        let oneMinusT = 1.0 - t
        return 3.0 * oneMinusT * oneMinusT * t * p1
             + 3.0 * oneMinusT * t * t * p2
             + t * t * t
    }

    private static func bezierComponentDerivative(_ t: Double, p1: Double, p2: Double) -> Double {
        let oneMinusT = 1.0 - t
        return 3.0 * oneMinusT * oneMinusT * p1
             + 6.0 * oneMinusT * t * (p2 - p1)
             + 3.0 * t * t * (1.0 - p2)
    }

    private func startTextBreathing() {
        guard !isComplete else { return }
        // Android: tween(2000ms, Reverse) = 2.0s one-way, 4.0s full cycle
        withAnimation(
            .easeInOut(duration: 2.0)
            .repeatForever(autoreverses: true)
        ) {
            pulseOpacity = 0.85
        }
    }

    private func stopAnimations() {
        withAnimation(.easeOut(duration: 0.3)) {
            pulseOpacity = 1.0
        }
    }
}

#Preview("Running") {
    ZStack {
        Color.backgroundDark.ignoresSafeArea()

        CircularTimerView(
            progress: 0.0,
            status: .running,
            rangeText: "30s - 2m"
        )
    }
}

#Preview("Complete") {
    ZStack {
        Color.backgroundDark.ignoresSafeArea()

        CircularTimerView(
            progress: 1.0,
            status: .complete
        )
    }
}
