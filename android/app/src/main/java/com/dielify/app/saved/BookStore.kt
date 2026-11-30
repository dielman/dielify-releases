package com.dielify.app.saved

import android.content.Context
import com.dielify.app.net.ApiError
import com.dielify.app.net.BookPage
import com.dielify.app.net.Server
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.Request
import java.io.File
import java.io.IOException

/**
 * Audiobooks kept on the phone (1.2 step 3): filesDir/books/<id>/<file index>.audio + cover.jpg + page.json, and
 * index.json. The player plays the phone copy first (MediaItems.localFile), so a kept book plays with no connection;
 * your place is still sent to the PC when it can be reached.
 */
object BookStore {
    @Serializable
    data class Kept(val id: String, val title: String, val authors: String, val size: Long, val savedAt: Long, val files: Int)

    private val json = Json { ignoreUnknownKeys = true }
    private var dir: File? = null
    private val lock = Any()
    private val _kept = MutableStateFlow<Map<String, Kept>>(emptyMap())
    val kept: StateFlow<Map<String, Kept>> = _kept.asStateFlow()
    private val _saving = MutableStateFlow<Map<String, Float>>(emptyMap())
    /** Books being copied now: id -> how far (0..1). */
    val saving: StateFlow<Map<String, Float>> = _saving.asStateFlow()

    fun init(context: Context) {
        if (dir != null) return
        dir = File(context.filesDir, "books").apply { mkdirs() }
        _kept.value = runCatching {
            json.decodeFromString<List<Kept>>(File(dir, "index.json").readText()).associateBy { it.id }
        }.getOrDefault(emptyMap())
    }

    private fun bookDir(id: String) = dir?.let { File(it, id) }

    fun file(id: String, idx: Int): File? =
        bookDir(id)?.let { File(it, "$idx.audio") }?.takeIf { it.exists() && _kept.value.containsKey(id) }

    fun coverFile(id: String): File? = bookDir(id)?.let { File(it, "cover.jpg") }?.takeIf { it.exists() }

    /** The book's page as it was when it was kept (for playing it with no connection). */
    fun page(id: String): BookPage? = bookDir(id)?.let { File(it, "page.json") }?.takeIf { it.exists() }
        ?.let { runCatching { json.decodeFromString(BookPage.serializer(), it.readText()) }.getOrNull() }

    suspend fun keep(server: Server, p: BookPage) = withContext(Dispatchers.IO) {
        val id = p.book.id
        val d = bookDir(id) ?: throw IOException("Not ready")
        if (_saving.value.containsKey(id)) return@withContext
        d.mkdirs()
        _saving.value = _saving.value + (id to 0f)
        try {
            val total = p.files.sumOf { it.durationS }.coerceAtLeast(1.0)
            var doneS = 0.0
            var bytes = 0L
            for (f in p.files) {
                val out = File(d, "${f.idx}.audio")
                if (!out.exists()) {
                    val tmp = File(d, "${f.idx}.part")
                    val url = server.url(f.streamUrl) ?: throw IOException("Not signed in")
                    server.http.newCall(Request.Builder().url(url).build()).execute().use { r ->
                        if (r.code == 401) throw ApiError("Sign-in refused", 401)
                        if (!r.isSuccessful) throw IOException("The PC answered HTTP ${r.code}")
                        val len = r.body.contentLength()
                        tmp.outputStream().use { o ->
                            val input = r.body.byteStream()
                            val buf = ByteArray(1 shl 16)
                            var got = 0L
                            var shown = 0L
                            while (true) {
                                val n = input.read(buf)
                                if (n < 0) break
                                o.write(buf, 0, n)
                                got += n
                                if (len > 0 && got - shown > len / 50) {
                                    shown = got
                                    val part = f.durationS * got / len
                                    _saving.value = _saving.value + (id to ((doneS + part) / total).toFloat().coerceIn(0f, 1f))
                                }
                            }
                        }
                    }
                    if (!tmp.renameTo(out)) throw IOException("Couldn't store the book on the phone")
                }
                bytes += out.length()
                doneS += f.durationS
                _saving.value = _saving.value + (id to (doneS / total).toFloat().coerceIn(0f, 1f))
            }
            if (p.book.coverUrl != null) runCatching { server.fetchTo("/api/books/$id/cover", File(d, "cover.jpg")) }
            File(d, "page.json").writeText(json.encodeToString(BookPage.serializer(), p))
            write(_kept.value + (id to Kept(id, p.book.title, p.book.authors.joinToString(", "), bytes,
                System.currentTimeMillis(), p.files.size)))
        } finally {
            _saving.value = _saving.value - id
        }
    }

    fun remove(id: String) {
        bookDir(id)?.deleteRecursively()
        write(_kept.value - id)
    }

    private fun write(map: Map<String, Kept>) = synchronized(lock) {
        _kept.value = map
        val d = dir ?: return@synchronized
        runCatching { File(d, "index.json").writeText(json.encodeToString(kotlinx.serialization.builtins.ListSerializer(Kept.serializer()), map.values.toList())) }
    }
}
