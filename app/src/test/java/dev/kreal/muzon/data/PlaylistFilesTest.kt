package dev.kreal.muzon.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PlaylistFilesTest {
    /** A folder in memory that, like the phone's storage, does not tell upper from lower case. */
    private class Folder(vararg files: Pair<String, String>) : PlaylistFiles.Store {
        val files = linkedMapOf(*files)
        override fun names() = files.keys.toSet()
        override fun read(name: String) = files[name]
        override fun write(name: String, text: String): Boolean {
            check(files.keys.none { it != name && it.equals(name, true) }) { "$name differs from a file only by case" }
            files[name] = text
            return true
        }
        override fun delete(name: String) { files.remove(name) }
    }

    private val foreign = "#EXTM3U\n/Users/someone/Music/Artist/Song.mp3\n"
    private fun ours(vararg lines: String) = PlaylistFiles.header() + lines.joinToString("") { "$it\n" }

    @Test
    fun aFileOfAnotherProgramWithTheSameNameStaysWhole() {
        val folder = Folder("Favourites.m3u8" to foreign, "Rock.m3u8" to foreign)
        val written = PlaylistFiles.sync(folder, listOf("Favourites.m3u8" to ours("../a.mp3"), "Rock.m3u8" to ours("../b.mp3")), emptySet())

        assertEquals(foreign, folder.files["Favourites.m3u8"])
        assertEquals(foreign, folder.files["Rock.m3u8"])
        assertEquals(ours("../a.mp3"), folder.files["Favourites (Muz On).m3u8"])
        assertEquals(ours("../b.mp3"), folder.files["Rock (Muz On).m3u8"])
        assertEquals(setOf("Favourites (Muz On).m3u8", "Rock (Muz On).m3u8"), written)
    }

    @Test
    fun theNextWritesGoToTheSameFileBesideIt() {
        val folder = Folder("Favourites.m3u8" to foreign)
        var written = PlaylistFiles.sync(folder, listOf("Favourites.m3u8" to ours("../a.mp3")), emptySet())
        written = PlaylistFiles.sync(folder, listOf("Favourites.m3u8" to ours("../a.mp3", "../b.mp3")), written)

        assertEquals(setOf("Favourites.m3u8", "Favourites (Muz On).m3u8"), folder.names())
        assertEquals(foreign, folder.files["Favourites.m3u8"])
        assertEquals(ours("../a.mp3", "../b.mp3"), folder.files["Favourites (Muz On).m3u8"])
        assertEquals(setOf("Favourites (Muz On).m3u8"), written)
    }

    @Test
    fun aNameThatDiffersOnlyByCaseIsTheSameFile() {
        val folder = Folder("favourites.M3U8" to foreign)
        PlaylistFiles.sync(folder, listOf("Favourites.m3u8" to ours("../a.mp3")), emptySet())

        assertEquals(foreign, folder.files["favourites.M3U8"])
        assertEquals(ours("../a.mp3"), folder.files["Favourites (Muz On).m3u8"])
    }

    @Test
    fun theAppsOwnFilesAreReplacedAndDeleted() {
        val folder = Folder("Favourites.m3u8" to "old", "Gone.m3u8" to "old", "Theirs.m3u8" to foreign)
        val written = PlaylistFiles.sync(folder, listOf("Favourites.m3u8" to ours("../a.mp3"), "New.m3u8" to ours()), setOf("Favourites.m3u8", "Gone.m3u8"))

        assertEquals(ours("../a.mp3"), folder.files["Favourites.m3u8"])
        assertEquals(setOf("Favourites.m3u8", "Theirs.m3u8", "New.m3u8"), folder.names())
        assertEquals(setOf("Favourites.m3u8", "New.m3u8"), written)
    }

    @Test
    fun aMarkedFileIsTheAppsEvenWhenTheListOfThemIsGone() {
        val folder = Folder("Favourites.m3u8" to ours("../a.mp3"))
        val written = PlaylistFiles.sync(folder, listOf("Favourites.m3u8" to ours("../b.mp3")), emptySet())

        assertEquals(mapOf("Favourites.m3u8" to ours("../b.mp3")), folder.files)
        assertEquals(setOf("Favourites.m3u8"), written)
    }

    @Test
    fun twoPlaylistsOfOneNameGetAFileEach() {
        val folder = Folder()
        PlaylistFiles.sync(folder, listOf("Rock.m3u8" to ours("../a.mp3"), "Rock.m3u8" to ours("../b.mp3")), emptySet())

        assertEquals(ours("../a.mp3"), folder.files["Rock.m3u8"])
        assertEquals(ours("../b.mp3"), folder.files["Rock (Muz On).m3u8"])
    }

    @Test
    fun namesAndMarks() {
        assertTrue(PlaylistFiles.isMarked(ours("../a.mp3")))
        assertFalse(PlaylistFiles.isMarked(foreign))
        assertEquals("Rock", PlaylistFiles.playlistName("Rock (Muz On).m3u8", marked = true))
        assertEquals("Rock", PlaylistFiles.playlistName("Rock (Muz On 2).m3u8", marked = true))
        assertEquals("Rock (Muz On)", PlaylistFiles.playlistName("Rock (Muz On).m3u8", marked = false))
        assertTrue(PlaylistFiles.isFavourites("favourites.m3u8"))
        assertTrue(PlaylistFiles.isFavourites("Favourites (Muz On).m3u8"))
        assertFalse(PlaylistFiles.isFavourites("Favourites of mine.m3u8"))
    }
}
