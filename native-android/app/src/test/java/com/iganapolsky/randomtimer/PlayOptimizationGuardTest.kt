package com.iganapolsky.randomtimer

import com.google.common.truth.Truth.assertWithMessage
import java.io.File
import org.junit.Test

/**
 * Guards against regressions in Google Play's Android edge-to-edge and R8 optimization requirements.
 */
class PlayOptimizationGuardTest {
    private val repoRoot: File by lazy {
        generateSequence(File(checkNotNull(System.getProperty("user.dir")))) { it.parentFile }
            .first { dir -> File(dir, "native-android").isDirectory }
    }

    @Test
    fun themeContainsNoDeprecatedEdgeToEdgeAttributes() {
        val themes = File(repoRoot, "native-android/app/src/main/res/values/themes.xml").readText()
        for (deprecatedAttr in listOf(
            "android:statusBarColor",
            "android:navigationBarColor",
            "windowOptOutEdgeToEdgeEnforcement",
        )) {
            assertWithMessage("themes.xml must not set deprecated edge-to-edge attribute '$deprecatedAttr'")
                .that(themes)
                .doesNotContain(deprecatedAttr)
        }
    }

    @Test
    fun mainActivityCallsEnableEdgeToEdgeBeforeSuperOnCreate() {
        val source =
            File(
                repoRoot,
                "native-android/app/src/main/java/com/iganapolsky/randomtimer/MainActivity.kt",
            ).readText()
        val edgeToEdgeIndex = source.indexOf("enableEdgeToEdge(")
        val superOnCreateIndex = source.indexOf("super.onCreate(savedInstanceState)")

        assertWithMessage("MainActivity must call enableEdgeToEdge()").that(edgeToEdgeIndex).isAtLeast(0)
        assertWithMessage("MainActivity must call super.onCreate()").that(superOnCreateIndex).isAtLeast(0)
        assertWithMessage("enableEdgeToEdge() must run before super.onCreate(savedInstanceState)")
            .that(edgeToEdgeIndex)
            .isLessThan(superOnCreateIndex)
        assertWithMessage("MainActivity must keep light status bar icons via SystemBarStyle.dark")
            .that(source)
            .contains("statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT)")
        assertWithMessage("MainActivity must keep light navigation bar icons via SystemBarStyle.dark")
            .that(source)
            .contains("navigationBarStyle = SystemBarStyle.dark(Color.TRANSPARENT)")
    }

    @Test
    fun setupScreenAndSheetsUseSafeDrawingInsets() {
        val setup =
            File(
                repoRoot,
                "native-android/app/src/main/java/com/iganapolsky/randomtimer/ui/screens/TimerSetupScreen.kt",
            ).readText()
        val sheets =
            File(
                repoRoot,
                "native-android/app/src/main/java/com/iganapolsky/randomtimer/ui/components/HomeSections.kt",
            ).readText()

        assertWithMessage("TimerSetupScreen Scaffold must use WindowInsets.safeDrawing")
            .that(setup)
            .contains("contentWindowInsets = WindowInsets.safeDrawing")
        assertWithMessage("FullHeightSheet must use WindowInsets.safeDrawing for horizontal/bottom insets")
            .that(sheets)
            .contains("WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)")
    }

    @Test
    fun releaseBuildEnablesR8MinificationAndResourceShrinkingWithoutBroadKeepRules() {
        val buildGradle = File(repoRoot, "native-android/app/build.gradle.kts").readText()
        val proguardRules = File(repoRoot, "native-android/app/proguard-rules.pro").readText()
        val keepXml = File(repoRoot, "native-android/app/src/main/res/raw/keep.xml").readText()

        assertWithMessage("Release build must enable R8 minification")
            .that(buildGradle)
            .contains("isMinifyEnabled = true")
        assertWithMessage("Release build must enable resource shrinking")
            .that(buildGradle)
            .contains("isShrinkResources = true")
        assertWithMessage("Release build must use proguard-android-optimize.txt")
            .that(buildGradle)
            .contains("proguard-android-optimize.txt")
        assertWithMessage("Raw audio assets accessed via getIdentifier must stay protected in keep.xml")
            .that(keepXml)
            .contains("tools:keep=\"@raw/*\"")

        val activeRuleLines =
            proguardRules
                .lineSequence()
                .map(String::trim)
                .filter { it.isNotEmpty() && !it.startsWith("#") }
                .toList()

        for (forbiddenRule in listOf(
            "-keep class androidx.compose.**",
            "-keep class com.iganapolsky.randomtimer.domain.model.**",
            "kotlinx.serialization",
            "-dontoptimize",
            "-dontobfuscate",
            "-dontshrink",
        )) {
            assertWithMessage("proguard-rules.pro must not contain active rule '$forbiddenRule'")
                .that(activeRuleLines.any { it.contains(forbiddenRule) })
                .isFalse()
        }
    }
}
