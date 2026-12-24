# Keep Chaquopy Python bridge classes intact
-keep class com.chaquo.python.** { *; }
-keepclassmembers class com.medyagunlugu.app.MainActivity$AndroidJsBridge {
    @android.webkit.JavascriptInterface <methods>;
}
