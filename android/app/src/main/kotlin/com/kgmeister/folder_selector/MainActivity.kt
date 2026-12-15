package com.kgmeister.folder_selector

import android.content.Intent
import android.os.Environment
import android.provider.DocumentsContract
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "folder_selector/actions")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "openFolder" -> {
                        val path = call.argument<String>("path")
                        if (path == null) {
                            result.error("NO_PATH", "Missing path", null)
                        } else {
                            result.success(openFolder(path))
                        }
                    }
                    "openUrl" -> {
                        val url = call.argument<String>("url")
                        if (url == null) {
                            result.error("NO_URL", "Missing url", null)
                        } else {
                            result.success(openUrl(url))
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }

    private fun openUrl(url: String): Boolean {
        return try {
            startActivity(
                Intent(Intent.ACTION_VIEW, android.net.Uri.parse(url))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
            true
        } catch (e: Exception) {
            false
        }
    }

    /** Turns /storage/emulated/0/a/b into the document id "primary:a/b". */
    private fun documentIdFor(path: String): String {
        val primary = Environment.getExternalStorageDirectory().absolutePath.trimEnd('/')
        if (path == primary || path.startsWith("$primary/")) {
            return "primary:" + path.removePrefix(primary).trimStart('/')
        }
        val rest = path.removePrefix("/storage/").trimStart('/')
        val volume = rest.substringBefore('/')
        val inner = if (rest.contains('/')) rest.substringAfter('/') else ""
        return "$volume:$inner"
    }

    private fun openFolder(path: String): Boolean {
        val uri = DocumentsContract.buildDocumentUri(
            "com.android.externalstorage.documents", documentIdFor(path)
        )
        val types = listOf(DocumentsContract.Document.MIME_TYPE_DIR, "resource/folder")
        for (type in types) {
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, type)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            try {
                startActivity(intent)
                return true
            } catch (e: Exception) {
                // Try the next type.
            }
        }
        return false
    }
}
