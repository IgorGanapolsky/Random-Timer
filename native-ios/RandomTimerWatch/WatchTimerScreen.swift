import SwiftUI

/// The running drill. Colors as on the phones: green round, red signal, amber rest, gray pause.
/// A round never hints at the time left; only the rest counts down.
struct WatchTimerScreen: View {
    let model: WatchTimerModel
    let session: WatchTimerSession

    var body: some View {
        if session.phase == .finished {
            finished
        } else {
            NavigationStack {
                ring
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .toolbar { ToolbarItemGroup(placement: .bottomBar) { controls } }
                    .containerBackground(isSignalling ? color.opacity(0.35) : .clear, for: .navigation)
            }
        }
    }

    private var isSignalling: Bool { session.phase == .signal && !session.isPaused }

    private var color: Color {
        if session.isPaused { return .textSecondary }
        switch session.phase {
        case .round, .finished: return .timerActive
        case .signal: return .timerDanger
        case .rest: return .timerWarning
        }
    }

    private var title: String {
        if session.isPaused { return "Paused" }
        switch session.phase {
        case .round: return session.config.restSeconds > 0 ? "Work" : "Get ready"
        case .signal: return session.config.restSeconds > 0 ? "Time!" : "Go!"
        case .rest: return "Rest"
        case .finished: return "Done"
        }
    }

    private var ring: some View {
        ZStack {
            Circle().stroke(color.opacity(0.25), lineWidth: 8)
            if session.phase == .rest {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    Circle()
                        .trim(from: 0, to: restLeft(at: context.date))
                        .stroke(color, style: StrokeStyle(lineWidth: 8, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                }
            } else {
                Circle().stroke(color, lineWidth: 8)
            }
            VStack(spacing: 2) {
                Text(title)
                    .font(.title3.bold())
                    .foregroundStyle(color)
                    .accessibilityIdentifier("phase")
                if session.phase == .rest {
                    Text(
                        timerInterval: session.phaseStartedAt...session.phaseEndsAt,
                        pauseTime: session.pausedAt,
                        countsDown: true
                    )
                    .font(.title2.monospacedDigit())
                    .multilineTextAlignment(.center)
                } else {
                    Text(session.config.rangeText).font(.footnote)
                }
                if session.config.repeatEnabled {
                    Text("Round \(session.round)")
                        .font(.footnote)
                        .foregroundStyle(Color.textSecondary)
                        .accessibilityIdentifier("round")
                }
            }
            .minimumScaleFactor(0.6)
            .lineLimit(1)
            .padding(16)
        }
        // Square, so the text shrinks to the ring and not to the whole screen.
        .aspectRatio(1, contentMode: .fit)
        .padding(4)
    }

    private func restLeft(at date: Date) -> Double {
        let total = session.phaseEndsAt.timeIntervalSince(session.phaseStartedAt)
        guard total > 0 else { return 0 }
        return min(max(session.phaseEndsAt.timeIntervalSince(session.pausedAt ?? date) / total, 0), 1)
    }

    /// End stays in its place. On a signal the other button turns from Pause to Silence, so a tap that comes
    /// just too late never ends the drill. A double tap of the fingers presses it too.
    @ViewBuilder
    private var controls: some View {
        Button(role: .destructive) { model.end() } label: { Image(systemName: "xmark") }
            .accessibilityLabel("End")
            .accessibilityIdentifier("end")
            .tint(Color.timerDanger)
        Spacer()
        if isSignalling {
            Button { model.silence() } label: { Image(systemName: "bell.slash.fill") }
                .disabled(session.isSilenced)
                .handGestureShortcut(.primaryAction)
                .accessibilityLabel("Silence")
                .accessibilityIdentifier("silence")
        } else {
            Button { model.togglePause() } label: {
                Image(systemName: session.isPaused ? "play.fill" : "pause.fill")
            }
            .handGestureShortcut(.primaryAction)
            .accessibilityLabel(session.isPaused ? "Resume" : "Pause")
            .accessibilityIdentifier("pause")
        }
    }

    private var finished: some View {
        VStack(spacing: 8) {
            Image(systemName: "checkmark.circle.fill").font(.largeTitle).foregroundStyle(Color.timerActive)
            Text("Done").font(.title3.bold()).accessibilityIdentifier("phase")
            Text(session.activeTime(at: .now).formattedDuration).foregroundStyle(Color.textSecondary)
            if model.savedToHealth == true {
                Text("Saved to Health").font(.footnote).foregroundStyle(Color.textSecondary)
            }
            Button("OK") { model.end() }.handGestureShortcut(.primaryAction)
        }
    }
}
