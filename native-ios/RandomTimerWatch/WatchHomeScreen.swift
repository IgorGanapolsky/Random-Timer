import SwiftUI

/// Your own timer and the drills from the iPhone home screen. One tap starts.
struct WatchHomeScreen: View {
    let model: WatchTimerModel

    var body: some View {
        NavigationStack {
            List {
                Section("Your timer") {
                    Button { model.startOwnTimer() } label: {
                        row("Start", range: model.config.rangeText)
                    }
                    .accessibilityIdentifier("start_own_timer")
                    NavigationLink("Change range") { WatchRangeScreen(model: model) }
                        .accessibilityIdentifier("change_range")
                }
                Section("Drills") {
                    ForEach(TimerPreset.defaults) { preset in
                        Button { model.start(preset: preset) } label: {
                            row(preset.name, range: TimerConfig(preset: preset).rangeText)
                        }
                        .accessibilityIdentifier("drill_\(preset.id)")
                    }
                }
            }
            .navigationTitle("Rand Timer")
        }
    }

    private func row(_ title: String, range: String) -> some View {
        HStack {
            VStack(alignment: .leading) {
                Text(title).font(.headline)
                Text(range).font(.footnote).foregroundStyle(Color.textSecondary)
            }
            Spacer()
            Image(systemName: "play.fill").foregroundStyle(Color.accentText).accessibilityHidden(true)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Sets the range on the watch itself, for training without the iPhone.
struct WatchRangeScreen: View {
    let model: WatchTimerModel

    private static let gap = 5

    private var limit: Int { model.isPro ? TimerConfig.maxSecondsPro : TimerConfig.maxSecondsFree }

    var body: some View {
        Form {
            Picker("Shortest", selection: minimum) { options(TimerConfig.minimumFloorSeconds...(limit - Self.gap)) }
                .accessibilityIdentifier("shortest")
            Picker("Longest", selection: maximum) { options((model.config.minSeconds + Self.gap)...limit) }
                .accessibilityIdentifier("longest")
            Toggle("Repeat", isOn: repeats)
            if !model.isPro {
                Text("Up to 5 minutes. Pro on your iPhone allows up to 60.")
                    .font(.footnote)
                    .foregroundStyle(Color.textSecondary)
            }
        }
        .navigationTitle("Range")
    }

    private var minimum: Binding<Int> {
        Binding { model.config.minSeconds } set: { value in
            change(min: value, max: max(model.config.maxSeconds, value + Self.gap))
        }
    }

    private var maximum: Binding<Int> {
        Binding { model.config.maxSeconds } set: { change(min: model.config.minSeconds, max: $0) }
    }

    private var repeats: Binding<Bool> {
        Binding { model.config.repeatEnabled } set: { on in
            model.setRange(
                minSeconds: model.config.minSeconds,
                maxSeconds: model.config.maxSeconds,
                repeatEnabled: on
            )
        }
    }

    private func change(min: Int, max: Int) {
        model.setRange(minSeconds: min, maxSeconds: max, repeatEnabled: model.config.repeatEnabled)
    }

    /// Fine steps for short times, coarse ones for long times. The iPhone can set times in between, so those are added.
    private func options(_ range: ClosedRange<Int>) -> some View {
        let steps = Array(stride(from: 5, to: 60, by: 5))
            + Array(stride(from: 60, to: 300, by: 15))
            + Array(stride(from: 300, through: 3600, by: 60))
        let values = Set(steps + [range.lowerBound, range.upperBound, model.config.minSeconds, model.config.maxSeconds])
            .filter(range.contains)
            .sorted()
        return ForEach(values, id: \.self) { Text(TimeInterval($0).formattedDuration).tag($0) }
    }
}
