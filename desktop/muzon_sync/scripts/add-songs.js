// Adds files to the library of Music on the Mac.
//   osascript -l JavaScript add-songs.js <file with one path per line>
ObjC.import('Foundation')

function run(argv) {
    const text = $.NSString.stringWithContentsOfFileEncodingError(argv[0], $.NSUTF8StringEncoding, null).js
    const Music = Application('Music')
    let added = 0
    text.split('\n').filter(Boolean).forEach(path => {
        if (Music.add([Path(path)])) added++
    })
    return String(added)
}
