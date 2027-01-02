import Foundation
import UserNotifications
import AVFoundation
import CoreHaptics
import MediaPlayer
import UIKit
import os

/// Service for managing notifications and alarm sounds
@MainActor
final class NotificationService: NSObject, TimerNotificationHandling {

    private(set) var audioPlayer: AVAudioPlayer?
    private let packStore: ProAudioPackStore
    /// Set to true when user taps the alarm notification
    private(set) var didTapAlarmNotification = false

    /// Callback invoked when Bluetooth/CarPlay media button is pressed during alarm.
    /// Must mirror tapping the timer circle: silence alarm and keep user on timer screen.
    var onMediaButtonSilence: (() -> Void)?

    /// Callback invoked when user taps "Stop" action on the notification.
    var onNotificationStop: (() -> Void)?

    /// Callback invoked when user taps "Silence" action on the notification
    var onNotificationSilence: (() -> Void)?

    /// Supplies alarm state for hardware volume button handling.
    var alarmVolumePolicyState: () -> (status: TimerStatus?, isAlarmSilenced: Bool) = { (nil, false) }

    // MARK: - Core Haptics

    private var volumeObservation: NSKeyValueObservation?
    private var observedOutputVolume: Float = 0
    private var volumeSilenceObserverArmed = false
    private var hiddenVolumeView: MPVolumeView?

    private var hapticEngine: CHHapticEngine?
    private var hapticPlayer: CHHapticPatternPlayer?
    private var vibrationTimer: Timer?

    init(packStore: ProAudioPackStore = .shared) {
        self.packStore = packStore
        super.init()
        UNUserNotificationCenter.current().delegate = self
        registerNotificationActions()
        // Here, not with the network check later, so that it also happens offline.
        UNUserNotificationCenter.current().removePendingNotificationRequests(
            withIdentifiers: [MonthlyReminderID.repeating]
        )
        prepareHapticEngine()
        // Notification permission deferred to first timer start (not on launch)
    }

    // MARK: - Permissions

    func requestNotificationPermission() async {
        // Avoid blocking unit tests on system permission dialogs
        if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil {
            return
        }
        do {
            let granted = try await UNUserNotificationCenter.current().requestAuthorization(
                options: [.alert, .sound]
            )
            Logger.notification.debug("Notification permission granted: \(granted)")
        } catch {
            Logger.notification.error("Failed to request notification permission: \(error)")
        }
    }

    // MARK: - Notification Actions

    private func registerNotificationActions() {
        let stopAction = UNNotificationAction(
            identifier: "STOP_ACTION",
            title: "Stop",
            options: [.destructive, .foreground]
        )

        let silenceAction = UNNotificationAction(
            identifier: "SILENCE_ACTION",
            title: "Silence",
            options: []
        )

        let alarmCategory = UNNotificationCategory(
            identifier: "TIMER_ALARM",
            actions: [silenceAction, stopAction],
            intentIdentifiers: [],
            options: [.customDismissAction]
        )

        UNUserNotificationCenter.current().setNotificationCategories([alarmCategory])
    }

    // MARK: - Notifications

    func scheduleAlarmNotification(at date: Date, soundType: SoundType = .intense) async {
        await requestNotificationPermission()

        let content = UNMutableNotificationContent()
        content.title = "Time's Up!"
        content.body = "Your random timer has finished"
        content.sound = UNNotificationSound(named: UNNotificationSoundName(soundType.notificationSoundName))
        content.interruptionLevel = .timeSensitive
        content.categoryIdentifier = "TIMER_ALARM"

        await scheduleTimerNotification(content, at: date)
    }

    func scheduleRestOverNotification(at date: Date, nextRound: Int) async {
        let content = UNMutableNotificationContent()
        content.title = "Rest is over"
        content.body = "Open the app to start round \(nextRound)"
        content.sound = .default
        content.interruptionLevel = .timeSensitive

        await scheduleTimerNotification(content, at: date)
    }

    /// Replaces the pending one, so that only the end of the current round or rest is announced.
    private func scheduleTimerNotification(_ content: sending UNNotificationContent, at date: Date) async {
        let trigger = UNTimeIntervalNotificationTrigger(
            timeInterval: max(1, date.timeIntervalSinceNow),
            repeats: false
        )

        let request = UNNotificationRequest(
            identifier: "timer_alarm",
            content: content,
            trigger: trigger
        )

        do {
            try await UNUserNotificationCenter.current().add(request)
        } catch {
            Logger.notification.error("Failed to schedule notification: \(error)")
        }
    }

    func scheduleVoiceCalloutNotifications(
        totalDurationSeconds: Int,
        elapsedSeconds: Int,
        gender: VoiceGender
    ) async {
        await requestNotificationPermission()

        let center = UNUserNotificationCenter.current()
        cancelVoiceCalloutNotifications()

        let catalog = packStore.voiceCatalog(bundle: .main)
        let plan = voiceCalloutNotificationPlan(
            totalDurationSeconds: totalDurationSeconds,
            elapsedSeconds: elapsedSeconds,
            gender: gender,
            catalog: catalog,
            options: VoiceCalloutNotificationPlanOptions(
                audioExists: { [packStore] filename in
                    packStore.voiceAudioURL(for: filename, bundle: .main) != nil
                },
                pickIndex: { upperBound in
                    Int.random(in: 0..<upperBound)
                }
            )
        )

        for item in plan {
            guard let soundName = prepareVoiceNotificationSound(named: item.filename) else { continue }

            let content = UNMutableNotificationContent()
            content.title = "Voice Callout"
            content.body = item.text
            content.sound = UNNotificationSound(named: UNNotificationSoundName(soundName))
            content.interruptionLevel = .timeSensitive

            let trigger = UNTimeIntervalNotificationTrigger(
                timeInterval: TimeInterval(max(1, item.offsetSeconds)),
                repeats: false
            )
            let request = UNNotificationRequest(
                identifier: voiceCalloutNotificationIdentifier(offsetSeconds: item.offsetSeconds),
                content: content,
                trigger: trigger
            )
            do {
                try await center.add(request)
            } catch {
                Logger.notification.error("Failed to schedule voice callout notification: \(error)")
            }
        }
    }

    func cancelVoiceCalloutNotifications() {
        let ids = (1...TimerConfig.maxSecondsPro).map {
            voiceCalloutNotificationIdentifier(offsetSeconds: $0)
        }
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: ids)
    }

    private static let voiceCalloutNotificationPrefix = "voice_callout_"

    private func voiceCalloutNotificationIdentifier(offsetSeconds: Int) -> String {
        "\(Self.voiceCalloutNotificationPrefix)\(offsetSeconds)"
    }

    private func prepareVoiceNotificationSound(named filename: String) -> String? {
        guard let sourceURL = packStore.voiceAudioURL(for: filename, bundle: .main) else {
            Logger.notification.error("Voice notification asset missing: \(filename, privacy: .public)")
            return nil
        }

        do {
            let soundsDirectory = try notificationSoundsDirectory()
            let soundName = "voice_\(filename.replacingOccurrences(of: "/", with: "__")).mp3"
            let destination = soundsDirectory.appendingPathComponent(soundName, isDirectory: false)
            if !FileManager.default.fileExists(atPath: destination.path) {
                try FileManager.default.copyItem(at: sourceURL, to: destination)
            }
            return soundName
        } catch {
            Logger.notification.error("Failed to prepare voice notification sound: \(error)")
            return nil
        }
    }

    private func notificationSoundsDirectory() throws -> URL {
        let library = try FileManager.default.url(
            for: .libraryDirectory,
            in: .userDomainMask,
            appropriateFor: nil,
            create: true
        )
        let sounds = library.appendingPathComponent("Sounds", isDirectory: true)
        try FileManager.default.createDirectory(at: sounds, withIntermediateDirectories: true)
        return sounds
    }

    func cancelPendingNotifications() async {
        UNUserNotificationCenter.current().removeAllPendingNotificationRequests()
        UNUserNotificationCenter.current().removeAllDeliveredNotifications()
    }

    // MARK: - Audio

    private func activateAudioSession(forAlarm: Bool) {
        do {
            try AVAudioSession.sharedInstance().setCategory(
                .playback,
                mode: .default,
                options: forAlarm ? [.duckOthers] : [.mixWithOthers]
            )
            try AVAudioSession.sharedInstance().setActive(true)
        } catch {
            Logger.notification.error("Failed to activate audio session: \(error)")
        }
    }

    private func deactivateAudioSession() {
        // Never tear down the shared session while a voice cue/preview is playing.
        if AIVoiceCalloutService.shared.isPlayingVoice { return }
        do {
            try AVAudioSession.sharedInstance().setActive(
                false,
                options: .notifyOthersOnDeactivation
            )
        } catch {
            Logger.notification.error("Failed to deactivate audio session: \(error)")
        }
    }

    func playAlarmSound(type: SoundType = .intense, volume: Float = 1.0) {
        previewTimer?.invalidate()
        previewTimer = nil
        currentlyPreviewingSound = nil

        // Activate audio session with ducking for alarm
        activateAudioSession(forAlarm: true)

        // Activate media session for Bluetooth/CarPlay dismiss
        activateMediaSession()
        startVolumeButtonSilenceObserver()

        // Observe audio interruptions (phone calls, etc.)
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleAudioInterruption(_:)),
            name: AVAudioSession.interruptionNotification,
            object: AVAudioSession.sharedInstance()
        )

        let resourceName = soundResourceName(for: type)

        if let url = packStore.soundAudioURL(for: type, bundle: .main) {
            do {
                audioPlayer = try AVAudioPlayer(contentsOf: url)
                audioPlayer?.numberOfLoops = -1 // Loop indefinitely
                audioPlayer?.volume = volume
                audioPlayer?.prepareToPlay()
                audioPlayer?.play()
                Logger.notification.info("Playing alarm sound: \(resourceName) at volume \(volume)")
            } catch {
                Logger.notification.error("Failed to create audio player: \(error)")
            }
        } else {
            Logger.notification.error("Sound file not found in bundle: \(resourceName).mp3")
        }
    }

    @objc private func handleAudioInterruption(_ notification: Notification) {
        guard let userInfo = notification.userInfo,
              let typeValue = userInfo[AVAudioSessionInterruptionTypeKey] as? UInt,
              let type = AVAudioSession.InterruptionType(rawValue: typeValue) else { return }

        switch type {
        case .began:
            // Phone call or Siri — audio paused automatically by system
            Logger.notification.debug("Audio interruption began")
        case .ended:
            // Interruption ended — resume if we should
            if let optionsValue = userInfo[AVAudioSessionInterruptionOptionKey] as? UInt {
                let options = AVAudioSession.InterruptionOptions(rawValue: optionsValue)
                if options.contains(.shouldResume) {
                    audioPlayer?.play()
                    Logger.notification.debug("Audio interruption ended, resuming playback")
                }
            }
        @unknown default:
            break
        }
    }

    private var previewTimer: Timer?
    private var currentlyPreviewingSound: SoundType?
    private let previewVolumeStopDelay: TimeInterval = 1.5

    func playPreviewSound(type: SoundType, volume: Float) {
        // If same sound is already playing, stop it (toggle behavior)
        if currentlyPreviewingSound == type && audioPlayer?.isPlaying == true {
            stopPreview()
            return
        }

        stopPreview()
        activateAudioSession(forAlarm: false)

        let resourceName = soundResourceName(for: type)

        if let url = packStore.soundAudioURL(for: type, bundle: .main) {
            do {
                audioPlayer = try AVAudioPlayer(contentsOf: url)
                audioPlayer?.numberOfLoops = -1 // Loop while playing
                audioPlayer?.volume = volume
                audioPlayer?.prepareToPlay()
                audioPlayer?.play()
                currentlyPreviewingSound = type
                Logger.notification.debug("Playing preview sound: \(resourceName) at volume \(volume)")

                // Stop after 5 seconds
                schedulePreviewStop(after: 5.0)
            } catch {
                Logger.notification.error("Failed to play preview: \(error)")
            }
        } else {
            Logger.notification.error("Preview sound file not found: \(resourceName).mp3")
        }
    }

    func previewVolume(type: SoundType, volume: Float) {
        if currentlyPreviewingSound == type && audioPlayer?.isPlaying == true {
            audioPlayer?.volume = volume
            schedulePreviewStop(after: previewVolumeStopDelay)
            return
        }

        playPreviewSound(type: type, volume: volume)
        schedulePreviewStop(after: previewVolumeStopDelay)
    }

    var hasActiveAlarmAudio: Bool {
        audioPlayer != nil && currentlyPreviewingSound == nil
    }

    func stopPreview() {
        previewTimer?.invalidate()
        previewTimer = nil
        guard currentlyPreviewingSound != nil else { return }
        audioPlayer?.stop()
        audioPlayer = nil
        currentlyPreviewingSound = nil
        deactivateAudioSession()
    }

    func updatePreviewVolume(_ volume: Float) {
        audioPlayer?.volume = volume
    }

    private func schedulePreviewStop(after delay: TimeInterval) {
        previewTimer?.invalidate()
        previewTimer = Timer.scheduledTimer(withTimeInterval: delay, repeats: false) { [weak self] _ in
            Task { @MainActor in
                self?.stopPreview()
            }
        }
    }

    private func soundResourceName(for type: SoundType) -> String {
        proSoundResourceName(for: type)
    }

    // MARK: - Media Session (Bluetooth / CarPlay alarm controls)

    func handleMediaButtonSilenceAction() {
        onMediaButtonSilence?()
    }

    func handleNotificationStopAction() {
        didTapAlarmNotification = true
        onNotificationStop?()
    }

    func handleNotificationSilenceAction() {
        onNotificationSilence?()
    }

    func activateMediaSession() {
        let commandCenter = MPRemoteCommandCenter.shared()

        // Headset pause/play/stop should all behave like tapping the timer circle:
        // silence alarm and keep the user on the timer screen.
        commandCenter.pauseCommand.isEnabled = true
        commandCenter.pauseCommand.addTarget { [weak self] _ in
            self?.handleMediaButtonSilenceAction()
            return .success
        }

        // Some headsets map their single button to stop.
        commandCenter.stopCommand.isEnabled = true
        commandCenter.stopCommand.addTarget { [weak self] _ in
            self?.handleMediaButtonSilenceAction()
            return .success
        }

        // Some headsets map their single button to play/pause.
        commandCenter.playCommand.isEnabled = true
        commandCenter.playCommand.addTarget { [weak self] _ in
            self?.handleMediaButtonSilenceAction()
            return .success
        }

        // Set now playing info so the lock screen / Bluetooth shows our app
        MPNowPlayingInfoCenter.default().nowPlayingInfo = [
            MPMediaItemPropertyTitle: "Random Tactical Timer - Alarm",
            MPMediaItemPropertyArtist: "Random Tactical Timer"
        ]
    }

    func deactivateMediaSession() {
        let commandCenter = MPRemoteCommandCenter.shared()
        commandCenter.pauseCommand.removeTarget(nil)
        commandCenter.stopCommand.removeTarget(nil)
        commandCenter.playCommand.removeTarget(nil)
        commandCenter.pauseCommand.isEnabled = false
        commandCenter.stopCommand.isEnabled = false
        commandCenter.playCommand.isEnabled = false

        MPNowPlayingInfoCenter.default().nowPlayingInfo = nil
    }

    // MARK: - Hardware volume buttons

    func startVolumeButtonSilenceObserver() {
        stopVolumeButtonSilenceObserver()

        if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil {
            return
        }

        installHiddenVolumeViewIfNeeded()

        let session = AVAudioSession.sharedInstance()
        armVolumeButtonSilenceObserver(initialVolume: session.outputVolume)

        volumeObservation = session.observe(\.outputVolume, options: [.new]) { [weak self] observedSession, _ in
            Task { @MainActor in
                self?.handleOutputVolumeChange(observedSession.outputVolume)
            }
        }
    }

    func armVolumeButtonSilenceObserver(initialVolume: Float) {
        observedOutputVolume = initialVolume
        volumeSilenceObserverArmed = true
    }

    func stopVolumeButtonSilenceObserver() {
        volumeObservation?.invalidate()
        volumeObservation = nil
        volumeSilenceObserverArmed = false
        hiddenVolumeView?.removeFromSuperview()
        hiddenVolumeView = nil
    }

    func handleOutputVolumeChange(_ newVolume: Float) {
        if !volumeSilenceObserverArmed {
            volumeSilenceObserverArmed = true
            observedOutputVolume = newVolume
            return
        }

        let (status, isAlarmSilenced) = alarmVolumePolicyState()
        guard AlarmVolumeKeyPolicy.shouldSilenceOnVolumeChange(
            status: status,
            isAlarmSilenced: isAlarmSilenced,
            previousVolume: observedOutputVolume,
            newVolume: newVolume
        ) else {
            observedOutputVolume = newVolume
            return
        }

        observedOutputVolume = newVolume
        handleMediaButtonSilenceAction()
    }

    private func installHiddenVolumeViewIfNeeded() {
        guard hiddenVolumeView == nil else { return }
        guard let window = UIApplication.shared.connectedScenes
            .compactMap({ $0 as? UIWindowScene })
            .flatMap(\.windows)
            .first(where: \.isKeyWindow) else { return }

        let volumeView = MPVolumeView(frame: CGRect(x: -1000, y: -1000, width: 1, height: 1))
        volumeView.isHidden = true
        volumeView.alpha = 0.01
        window.addSubview(volumeView)
        hiddenVolumeView = volumeView
    }

    func stopAlarmSound() {
        NotificationCenter.default.removeObserver(
            self,
            name: AVAudioSession.interruptionNotification,
            object: AVAudioSession.sharedInstance()
        )
        stopVolumeButtonSilenceObserver()
        deactivateMediaSession()
        audioPlayer?.stop()
        audioPlayer = nil
        deactivateAudioSession()
    }

    /// Stops sound and vibration but keeps alarm state active (alarm UI stays visible)
    func silenceAlarm() {
        stopAlarmSound()
        stopVibration()
    }

    func clearNotificationTapFlag() {
        didTapAlarmNotification = false
    }

    // MARK: - Re-engagement Reminders

    func scheduleReengagementReminder() {
        let center = UNUserNotificationCenter.current()

        // Remove any existing re-engagement notifications
        center.removePendingNotificationRequests(withIdentifiers: ["reengagement_24h", "reengagement_72h"])

        // 24-hour reminder
        let content24 = UNMutableNotificationContent()
        content24.title = "Keep your streak alive"
        content24.body = "Train for chaos, not comfort. Your next random drill is waiting."
        content24.sound = .default

        let trigger24 = UNTimeIntervalNotificationTrigger(timeInterval: 24 * 3600, repeats: false)
        let request24 = UNNotificationRequest(identifier: "reengagement_24h", content: content24, trigger: trigger24)
        center.add(request24, withCompletionHandler: nil)

        // 72-hour reminder (if they miss the 24h one)
        let content72 = UNMutableNotificationContent()
        content72.title = "Don't break the habit"
        content72.body = "Fighters train when they don't feel like it. Open Random Tactical Timer."
        content72.sound = .default

        let trigger72 = UNTimeIntervalNotificationTrigger(timeInterval: 72 * 3600, repeats: false)
        let request72 = UNNotificationRequest(identifier: "reengagement_72h", content: content72, trigger: trigger72)
        center.add(request72, withCompletionHandler: nil)

        Logger.notification.debug("Scheduled re-engagement reminders at 24h and 72h")
    }

    func cancelReengagementReminders() {
        UNUserNotificationCenter.current().removePendingNotificationRequests(
            withIdentifiers: ["reengagement_24h", "reengagement_72h"]
        )
        Logger.notification.debug("Cancelled re-engagement reminders")
    }

    /// Announces a Pro audio pack once, on the 1st of its own month. Does nothing for a pack that is already out.
    func scheduleMonthlyContentReminder(releaseMonth: String, now: Date) {
        cancelMonthlyContentReminder()
        guard let fireDate = ProMonthlyContentMessaging.reminderDate(releaseMonth: releaseMonth, now: now) else {
            return
        }

        let messaging = ProMonthlyContentMessaging.notificationCopy(releaseMonth: releaseMonth)
        let content = UNMutableNotificationContent()
        content.title = messaging.title
        content.body = messaging.body
        content.sound = .default

        let trigger = UNCalendarNotificationTrigger(dateMatching: fireDate, repeats: false)
        let request = UNNotificationRequest(
            identifier: MonthlyReminderID.once,
            content: content,
            trigger: trigger
        )

        // iOS answers on a background thread. Without @Sendable, Swift 6 ties this to the main thread and crashes.
        UNUserNotificationCenter.current().add(request) { @Sendable error in
            if let error = error {
                Logger.notification.error("Failed to schedule monthly content reminder: \(error)")
            } else {
                Logger.notification.debug("Scheduled monthly content reminder for \(releaseMonth)")
            }
        }
    }

    func cancelMonthlyContentReminder() {
        UNUserNotificationCenter.current().removePendingNotificationRequests(
            withIdentifiers: [MonthlyReminderID.once, MonthlyReminderID.repeating]
        )
    }

    private enum MonthlyReminderID {
        static let once = "monthly_content_once"
        /// Up to 1.3.62 this one repeated on every 1st, naming the same old month each time.
        static let repeating = "monthly_content"
    }

    /// Test-only hook for simulating notification tap.
    func setDidTapAlarmNotificationForTesting(_ value: Bool) {
        didTapAlarmNotification = value
    }

    // MARK: - Haptics (Core Haptics)

    private func prepareHapticEngine() {
        guard CHHapticEngine.capabilitiesForHardware().supportsHaptics else { return }

        do {
            hapticEngine = try CHHapticEngine()
            hapticEngine?.resetHandler = { [weak self] in
                Task { @MainActor in
                    try? self?.hapticEngine?.start()
                }
            }
            try hapticEngine?.start()
        } catch {
            Logger.notification.error("Failed to start haptic engine: \(error)")
        }
    }

    func startVibration() {
        stopVibration()
        // Fire immediately
        triggerHapticBurst()
        // Repeat every 1.5 seconds
        vibrationTimer = Timer.scheduledTimer(withTimeInterval: 1.5, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.triggerHapticBurst()
            }
        }
    }

    func stopVibration() {
        vibrationTimer?.invalidate()
        vibrationTimer = nil
        try? hapticPlayer?.stop(atTime: CHHapticTimeImmediate)
        hapticPlayer = nil
    }

    /// Plays a strong double-tap haptic pattern using Core Haptics
    private func triggerHapticBurst() {
        guard CHHapticEngine.capabilitiesForHardware().supportsHaptics,
              let engine = hapticEngine else {
            // Fallback for devices without haptic engine
            let generator = UINotificationFeedbackGenerator()
            generator.notificationOccurred(.error)
            return
        }

        do {
            // Double-tap pattern: strong hit, brief pause, strong hit
            let events: [CHHapticEvent] = [
                CHHapticEvent(
                    eventType: .hapticTransient,
                    parameters: [
                        CHHapticEventParameter(parameterID: .hapticIntensity, value: 1.0),
                        CHHapticEventParameter(parameterID: .hapticSharpness, value: 0.8)
                    ],
                    relativeTime: 0
                ),
                CHHapticEvent(
                    eventType: .hapticTransient,
                    parameters: [
                        CHHapticEventParameter(parameterID: .hapticIntensity, value: 1.0),
                        CHHapticEventParameter(parameterID: .hapticSharpness, value: 0.8)
                    ],
                    relativeTime: 0.15
                )
            ]

            let pattern = try CHHapticPattern(events: events, parameters: [])
            hapticPlayer = try engine.makePlayer(with: pattern)
            try hapticPlayer?.start(atTime: CHHapticTimeImmediate)
        } catch {
            Logger.notification.error("Failed to play haptic: \(error)")
            // Fallback
            let generator = UINotificationFeedbackGenerator()
            generator.notificationOccurred(.error)
        }
    }
}

// MARK: - UNUserNotificationCenterDelegate

extension NotificationService: @preconcurrency UNUserNotificationCenterDelegate {
    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        // App is foregrounded — suppress the notification banner since the
        // alarm UI is already visible. Alarm sound is handled by AVAudioPlayer.
        return []
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse
    ) async {
        guard response.notification.request.identifier == "timer_alarm" else { return }

        switch response.actionIdentifier {
        case "STOP_ACTION":
            // User tapped "Stop" — dismiss alarm and return to the app
            handleNotificationStopAction()
        case "SILENCE_ACTION":
            // User tapped "Silence" — stop sound but keep alarm UI
            handleNotificationSilenceAction()
        case UNNotificationDefaultActionIdentifier:
            // User tapped the notification body
            didTapAlarmNotification = true
        default:
            break
        }
    }
}
