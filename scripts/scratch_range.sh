cd native-android && chmod +x gradlew && ./gradlew connectedDebugAndroidTest --no-daemon -PenableFirebasePlugins=false -Pandroid.testInstrumentationRunnerArguments.class=com.iganapolsky.randomtimer.ui.components.RangeTextFitTest
R=$?
cat app/build/outputs/androidTest-results/connected/debug/*.xml | grep -E '<testcase|cut off|AssertionError' | head -20
exit $R
