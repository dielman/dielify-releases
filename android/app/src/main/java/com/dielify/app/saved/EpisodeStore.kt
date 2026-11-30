package com.dielify.app.saved

import android.content.Context
import com.dielify.app.net.ApiError
import com.dielify.app.net.PodEpisode
import com.dielify.app.net.PodShow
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
 * Podcast episodes kept on the phone (1.1 step 4): filesDir/episodes/<id>.audio + index.json. The player plays
 * the phone copy first (MediaItems.localFile). A copy of an episode heard to the end goes 7 days later (the PC
 * does the same with its downloads).
 */
object EpisodeStore {
    @Serializable
    data class Kept(
        val id: String, val title: String, val show: String, val showId: String, val thumbnail: String? = null,
        val durationS: Int? = null, val size: Long = 0, val savedAt: Long = 0, val playedAt: Long? = null,
    )

    private const val REMOVE_PLAYED_AFTER_MS = 7L * 24 * 3600 * 1000
    private val json = Json { ignoreUnknownKeys = true }
    private var dir: File? = null
    private val lock = Any()
    private val _kept = MutableStateFlow<Map<String, Kept>>(emptyMap())
    val kept: StateFlow<Map<String, Kept>> = _kept.asStateFlow()
    private val _saving = MutableStateFlow<Map<String, Float>>(emptyMap())
    /** Episodes being copied to the phone now: id -> how far (0..1; 0 while the size isn't known). */
    val saving: StateFlow<Map<String, Float>> = _saving.asStateFlow()

    fun init(context: Context) {
        if (dir != null) return
        dir = File(context.filesDir, "episodes").apply { mkdirs() }
        _kept.value = runCatching {
            json.decodeFromString<List<Kept>>(File(dir, "index.json").readText()).associateBy { it.id }
        }.getOrDefault(emptyMap())
        cleanUp()
    }

    fun file(id: String): File? = dir?.let { File(it, "$id.audio") }?.takeIf { it.exists() && _kept.value.containsKey(id) }

    suspend fun keep(server: Server, e: PodEpisode, show: PodShow) = withContext(Dispatchers.IO) {
        val d = dir ?: throw IOException("Not ready")
        val tmp = File(d, "${e.id}.part")
        val url = server.url(e.streamUrl) ?: throw IOException("Not signed in")
        if (_saving.value.containsKey(e.id)) return@withContext
        _saving.value = _saving.value + (e.id to 0f)
        try {
            server.http.newCall(Request.Builder().url(url).build()).execute().use { r ->
                if (r.code == 401) throw ApiError("Sign-in refused", 401)
                if (!r.isSuccessful) throw IOException("The PC answered HTTP ${r.code}")
                val total = r.body.contentLength()
                tmp.outputStream().use { out ->
                    val input = r.body.byteStream()
                    val buf = ByteArray(1 shl 16)
                    var done = 0L
                    var shown = 0L
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        done += n
                        if (total > 0 && done - shown > total / 100) {
                            shown = done
                            _saving.value = _saving.value + (e.id to (done.toFloat() / total).coerceIn(0f, 1f))
                        }
                    }
                }
            }
        } catch (t: Throwable) {
            tmp.delete()
            throw t
        } finally {
            _saving.value = _saving.value - e.id
        }
        val audio = File(d, "${e.id}.audio")
        if (!tmp.renameTo(audio)) throw IOException("Couldn't store the episode on the phone")
        write(_kept.value + (e.id to Kept(e.id, e.title, show.title, show.id, e.thumbnail ?: show.thumbnail, e.durationS,
            audio.length(), System.currentTimeMillis())))
    }

    fun remove(id: String) {
        dir?.let { File(it, "$id.audio").delete() }
        write(_kept.value - id)
    }

    /** Heard to the end on this phone: the copy goes 7 days later. */
    fun played(id: String) {
        val k = _kept.value[id] ?: return
        if (k.playedAt == null) write(_kept.value + (id to k.copy(playedAt = System.currentTimeMillis())))
    }

    fun cleanUp() {
        val now = System.currentTimeMillis()
        _kept.value.values.filter { it.playedAt != null && now - it.playedAt > REMOVE_PLAYED_AFTER_MS }.forEach { remove(it.id) }
    }

    private fun write(map: Map<String, Kept>) = synchronized(lock) {
        _kept.value = map
        val d = dir ?: return@synchronized
        runCatching { File(d, "index.json").writeText(json.encodeToString(kotlinx.serialization.builtins.ListSerializer(Kept.serializer()), map.values.toList())) }
    }
}
