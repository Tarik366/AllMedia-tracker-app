package com.medyagunlugu.app

import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.view.ViewGroup
import android.webkit.JavascriptInterface
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.browser.customtabs.CustomTabsIntent
import androidx.core.content.pm.PackageInfoCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private val executor = Executors.newSingleThreadExecutor()
    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    private var pendingShareText: String? = null
    private var pageReady: Boolean = false
    private var localPort: Int = 0

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val cb = filePathCallback ?: return@registerForActivityResult
        filePathCallback = null
        val uris = WebChromeClient.FileChooserParams.parseResult(result.resultCode, result.data)
        cb.onReceiveValue(uris)
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        captureShareIntent(intent)

        val root = FrameLayout(this).apply {
            setBackgroundColor(0xFF090D16.toInt())
        }
        webView = WebView(this).apply {
            layoutParams = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
            setBackgroundColor(0xFF090D16.toInt())
        }
        root.addView(webView)
        setContentView(root)

        configureWebView()
        setupBackNavigation()
        bootEmbeddedPythonAndLoad()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        captureShareIntent(intent)
        deliverPendingShareIfReady()
    }

    private fun captureShareIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val shared = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim()
            if (!shared.isNullOrEmpty()) {
                pendingShareText = shared
            }
        }
    }

    private fun deliverPendingShareIfReady() {
        val shared = pendingShareText ?: return
        if (!pageReady) return
        pendingShareText = null
        val jsEscaped = shared
            .replace("\\", "\\\\")
            .replace("\"", "\\\"")
            .replace("\n", "\\n")
            .replace("\r", "")
        runOnUiThread {
            webView.evaluateJavascript(
                "window.__medyaHandleAndroidShare && window.__medyaHandleAndroidShare(\"$jsEscaped\");",
                null
            )
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        val s = webView.settings
        s.javaScriptEnabled = true
        s.domStorageEnabled = true
        s.databaseEnabled = true
        s.allowFileAccess = true
        s.allowContentAccess = true
        s.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        s.mediaPlaybackRequiresUserGesture = false
        s.setSupportZoom(false)

        webView.addJavascriptInterface(AndroidJsBridge(this), "MedyaAndroid")

        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val uri = request?.url ?: return false
                val host = uri.host ?: ""
                if (host == "127.0.0.1" || host == "localhost") {
                    return false
                }
                openExternalUrl(uri.toString())
                return true
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                pageReady = true
                deliverPendingShareIfReady()
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                this@MainActivity.filePathCallback?.onReceiveValue(null)
                this@MainActivity.filePathCallback = filePathCallback
                return try {
                    val chooserIntent = fileChooserParams?.createIntent()
                        ?: Intent(Intent.ACTION_GET_CONTENT).apply {
                            addCategory(Intent.CATEGORY_OPENABLE)
                            type = "*/*"
                        }
                    fileChooserLauncher.launch(chooserIntent)
                    true
                } catch (_: Exception) {
                    this@MainActivity.filePathCallback = null
                    false
                }
            }
        }

        webView.setDownloadListener { url, userAgent, contentDisposition, mimeType, _ ->
            try {
                if (url.startsWith("http://127.0.0.1") || url.startsWith("https://")) {
                    val fileName = URLUtil.guessFileName(url, contentDisposition, mimeType)
                    val req = DownloadManager.Request(Uri.parse(url)).apply {
                        setMimeType(mimeType)
                        addRequestHeader("User-Agent", userAgent)
                        setTitle(fileName)
                        setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                        setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, fileName)
                    }
                    val dm = getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
                    dm.enqueue(req)
                    Toast.makeText(this, "İndiriliyor: $fileName", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                Toast.makeText(this, "İndirme hatası: ${e.message}", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun setupBackNavigation() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                webView.evaluateJavascript(
                    "(function(){ return window.__medyaHandleBackPress ? window.__medyaHandleBackPress() : false; })()"
                ) { result ->
                    if (result != "true") {
                        isEnabled = false
                        onBackPressedDispatcher.onBackPressed()
                        isEnabled = true
                    }
                }
            }
        })
    }

    private fun bootEmbeddedPythonAndLoad() {
        executor.execute {
            try {
                val bundleDir = ensureBundleAssetsExtracted()
                val dataDir = File(filesDir, "data").apply { mkdirs() }

                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(applicationContext))
                }
                val py = Python.getInstance()
                val mod = py.getModule("backend.android_entry")
                localPort = mod.callAttr(
                    "start_android_server",
                    dataDir.absolutePath,
                    bundleDir.absolutePath,
                    0
                ).toInt()

                runOnUiThread {
                    webView.loadUrl("http://127.0.0.1:$localPort/")
                }
            } catch (e: Exception) {
                runOnUiThread {
                    Toast.makeText(
                        this,
                        "Medya Günlüğü başlatılamadı: ${e.message}",
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }
    }

    private fun ensureBundleAssetsExtracted(): File {
        val bundleDir = File(filesDir, "bundle")
        val stampFile = File(bundleDir, ".version_stamp")
        val curVersion = try {
            val info = packageManager.getPackageInfo(packageName, 0)
            PackageInfoCompat.getLongVersionCode(info).toString()
        } catch (_: Exception) {
            "250"
        }
        if (stampFile.isFile && stampFile.readText().trim() == curVersion) {
            return bundleDir
        }
        if (bundleDir.exists()) {
            bundleDir.deleteRecursively()
        }
        copyAssetTree("bundle", bundleDir)
        stampFile.writeText(curVersion)
        return bundleDir
    }

    private fun copyAssetTree(assetPath: String, destDir: File) {
        val children = assets.list(assetPath) ?: emptyArray()
        if (children.isEmpty()) {
            try {
                assets.open(assetPath).use { input ->
                    destDir.parentFile?.mkdirs()
                    destDir.outputStream().use { output -> input.copyTo(output) }
                }
            } catch (_: java.io.IOException) {
                destDir.mkdirs()
            }
            return
        }
        destDir.mkdirs()
        for (child in children) {
            copyAssetTree("$assetPath/$child", File(destDir, child))
        }
    }

    fun openExternalUrl(url: String) {
        runOnUiThread {
            try {
                CustomTabsIntent.Builder().build().launchUrl(this, Uri.parse(url))
            } catch (_: Exception) {
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                } catch (_: Exception) {
                    Toast.makeText(this, "Bağlantı açılamadı", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    override fun onDestroy() {
        if (isFinishing) {
            try {
                if (Python.isStarted()) {
                    Python.getInstance()
                        .getModule("backend.android_entry")
                        .callAttr("stop_android_server")
                }
            } catch (_: Exception) {
                // ignore shutdown error
            }
        }
        executor.shutdownNow()
        super.onDestroy()
    }

    class AndroidJsBridge(private val activity: MainActivity) {
        @JavascriptInterface
        fun openExternal(url: String) {
            if (url.startsWith("http://") || url.startsWith("https://")) {
                activity.openExternalUrl(url)
            }
        }
    }
}
