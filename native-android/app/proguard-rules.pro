# Random Timer R8/ProGuard Rules
#
# Keep this file narrow so R8 can shrink, optimize, and obfuscate the app and its libraries.
# Jetpack Compose, Hilt, Coroutines, DataStore, WorkManager, Firebase, PostHog, Billing, and
# AdMob ship their own consumer rules that AGP merges automatically, and
# proguard-android-optimize.txt preserves enum values()/valueOf(String) for DataStore lookups.
# Do not add broad package-wide wildcard rules (such as `-keep class androidx.compose.** { *; }`).
