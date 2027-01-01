import argparse
import sys
import time
import webbrowser


def main():
    parser = argparse.ArgumentParser(prog="muzon-sync", description="Keeps the music on this computer and on the phone in step.")
    parser.add_argument("--browser", action="store_true", help="open in the browser instead of a window")
    parser.add_argument("--serve", action="store_true", help="only print the address")
    parser.add_argument("--check", action="store_true", help="open the window, see that the page works, and quit")
    args = parser.parse_args()
    from muzon_sync.engine import Engine
    from muzon_sync.server import Server
    engine = Engine()
    webview = None
    if not (args.browser or args.serve):
        try:
            import webview
        except ImportError:
            args.browser = True
    if webview:
        try:
            return window(engine, Server, webview, args.check)
        except Exception as e:  # no web view in this system (webview.WebViewException and what its parts raise)
            if args.check:
                raise
            print("No window here (%s), opening the browser" % e, file=sys.stderr)
            args.browser = True
    server = Server(engine)
    engine.watch()
    print(server.url, flush=True)
    if args.browser:
        webbrowser.open(server.url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def window(engine, Server, webview, check=False):
    holder, works = {}, []

    def pick(what):
        kind = webview.FileDialog.OPEN if what == "library" else webview.FileDialog.FOLDER
        types = {"file_types": ("Music library (*.musicdb;*.xml)",)} if what == "library" else {}
        chosen = holder["window"].create_file_dialog(kind, **types)
        return (chosen[0] if isinstance(chosen, (list, tuple)) else chosen) if chosen else None

    server = Server(engine, pick)
    engine.watch()
    screen = webview.screens[0]
    size = engine.store.settings["window"] or [int(screen.width * 0.8), int(screen.height * 0.8)]
    width, height = min(size[0], screen.width), min(size[1], screen.height - 40)
    w = holder["window"] = webview.create_window("Muz On Sync", server.url, width=width, height=height, min_size=(min(900, width), min(600, height)),
                                                 background_color="#F4F2ED", text_select=False)

    def closing():
        engine.store.set(window=[w.width, w.height])
        if engine.busy and engine.job["kind"] == "apply" and not engine.stop.is_set():
            w.run_js("window.askClose && window.askClose()")
            return False
        engine.closing = True
        return True

    w.events.closing += closing

    def look():
        works.append(server.alive.wait(60))
        w.destroy()

    webview.start(look if check else None, private_mode=True)
    if check:
        print("window works" if works == [True] else "the page did not load")
        return 0 if works == [True] else 1
    # A copy under way ends with its file; the program does not wait for the phone for ever.
    end = time.time() + 5
    while engine.busy and time.time() < end:
        time.sleep(0.1)


if __name__ == "__main__":
    sys.exit(main())
