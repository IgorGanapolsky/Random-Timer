import SwiftUI

/// Primary action button with customizable colors and press-state feedback.
/// Heights are minimums, not fixed frames, so Dynamic Type grows the button
/// instead of clipping the label.
struct PrimaryButton: View {
    let title: String
    let action: () -> Void
    var backgroundColor: Color = .accentPrimary
    /// Always a light tone: fills use crimson/red accents; label must stay readable in sheets and under system tint.
    var foregroundColor: Color = Color.white
    /// Large default hit area (white on accentPrimary measures 4.8:1, WCAG AA).
    var minHeight: CGFloat = 64
    var labelFont: Font = .headline.weight(.bold)

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(labelFont)
                .multilineTextAlignment(.center)
                .minimumScaleFactor(0.65)
                .lineLimit(3)
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .foregroundStyle(foregroundColor)
                .foregroundColor(foregroundColor)
                .frame(maxWidth: .infinity, minHeight: minHeight)
                .background(
                    RoundedRectangle(cornerRadius: 16)
                        .fill(backgroundColor)
                )
                .contentShape(RoundedRectangle(cornerRadius: 16))
        }
        .buttonStyle(PressableButtonStyle())
        .tint(foregroundColor)
        .accessibilityLabel(title)
    }
}

/// Secondary (outline/glass) button with press-state feedback
struct SecondaryButton: View {
    let title: String
    let action: () -> Void
    var minHeight: CGFloat = 56

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.headline)
                .foregroundColor(.textPrimary)
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: minHeight)
                .background(Color.glassBackground)
                .clipShape(RoundedRectangle(cornerRadius: 16))
                .overlay(
                    RoundedRectangle(cornerRadius: 16)
                        .stroke(Color.glassBorder, lineWidth: 1)
                )
        }
        .buttonStyle(PressableButtonStyle())
        .accessibilityLabel(title)
    }
}

/// Danger/destructive action button
struct DangerButton: View {
    let title: String
    let action: () -> Void
    var minHeight: CGFloat = 56

    var body: some View {
        PrimaryButton(
            title: title,
            action: action,
            backgroundColor: .timerDestructive,
            minHeight: minHeight
        )
        .accessibilityLabel(title)
        .accessibilityAddTraits(.isButton)
    }
}

/// Button style that provides visual press feedback (scale + opacity)
struct PressableButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.97 : 1.0)
            .opacity(configuration.isPressed ? 0.85 : 1.0)
            .animation(.easeInOut(duration: 0.15), value: configuration.isPressed)
    }
}

#Preview {
    ZStack {
        Color.backgroundDark.ignoresSafeArea()

        VStack(spacing: 16) {
            PrimaryButton(title: "Start Timer") {}
            SecondaryButton(title: "Cancel") {}
            DangerButton(title: "Stop Alarm") {}
        }
        .padding()
    }
}
