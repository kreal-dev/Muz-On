package dev.kreal.muzon.data

/**
 * Which files in Music/Playlists the app may write. The folder is shared: another player, or a
 * computer the folder was copied from, keeps playlists there too, and a file of theirs with the name
 * the app wants (Favourites.m3u8 above all) must stay as it is. The app writes only files it made;
 * beside somebody else's it keeps its own, "Favourites (Muz On).m3u8".
 */
internal object PlaylistFiles {
    /** The folder, as far as writing playlists needs it. */
    interface Store {
        fun names(): Set<String>

        /** The text of a file, null when it cannot be read. */
        fun read(name: String): String?

        /** Replaces the file's text, making the file when there is none. False when that failed. */
        fun write(name: String, text: String): Boolean

        fun delete(name: String)
    }

    /**
     * A comment line in every file the app writes. It tells the app's files from others when the list
     * the app keeps of them is gone: after a fresh install, or on another phone.
     */
    const val MARK = "#MUZON"

    private val suffix = Regex(" \\(Muz On(?: \\d+)?\\)$")

    fun header(): String = "#EXTM3U\n$MARK\n"

    fun isMarked(text: String): Boolean = text.lineSequence().take(5).any { it.trim() == MARK }

    /** The name to try first, then the names beside a file that is not the app's. */
    private fun candidates(wanted: String): Sequence<String> {
        val stem = wanted.substringBeforeLast('.')
        val ext = wanted.substring(stem.length)
        return sequenceOf(wanted, "$stem (Muz On)$ext") + generateSequence(2) { it + 1 }.map { "$stem (Muz On $it)$ext" }
    }

    /** The playlist a file stands for: "Rock (Muz On).m3u8", written beside somebody's Rock.m3u8, is Rock. */
    fun playlistName(fileName: String, marked: Boolean): String =
        fileName.substringBeforeLast('.').let { if (marked) it.replace(suffix, "") else it }

    /** True for Favourites.m3u8 and for the app's own file beside one that is not its. */
    fun isFavourites(fileName: String): Boolean =
        fileName.substringAfterLast('.', "").lowercase().let { it == "m3u8" || it == "m3u" } &&
            fileName.substringBeforeLast('.').replace(suffix, "").equals("Favourites", true)

    /**
     * Writes [lists], pairs of the wanted file name and the text, and deletes the files of playlists
     * that are gone. [ours] are the names the app wrote before. Files that are neither in [ours] nor
     * carry [MARK] are never written or deleted. Returns the names the app's files have now.
     */
    fun sync(store: Store, lists: List<Pair<String, String>>, ours: Set<String>): Set<String> {
        val existing = store.names()
        // Storage on the phone does not tell Favourites.m3u8 from favourites.m3u8.
        fun onDisk(name: String) = existing.firstOrNull { it.equals(name, true) }
        val marked = HashMap<String, Boolean>()
        fun mine(file: String) = ours.any { it.equals(file, true) } || marked.getOrPut(file) { store.read(file)?.let(::isMarked) == true }

        val taken = HashSet<String>()
        val written = LinkedHashSet<String>()
        for ((wanted, text) in lists) {
            val name = candidates(wanted).map { onDisk(it) ?: it }.first { it.lowercase() !in taken && (onDisk(it) == null || mine(it)) }
            taken += name.lowercase()
            if (store.write(name, text)) {
                written += name
            } else if (onDisk(name) != null) {
                // Not written this time, still the app's: the next change tries again.
                written += name
            }
        }
        for (gone in ours) {
            if (gone.lowercase() !in taken) onDisk(gone)?.let(store::delete)
        }
        return written
    }
}
