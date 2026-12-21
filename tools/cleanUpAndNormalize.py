# menuTitle: Clean and normalize Roboto Delta sources
"""Run from tools/ in RoboFont with xTools4 and ufonormalizer installed.

Close source editors first. Git mode edits the working tree only.
Review and re-stage affected files. Background removal requires a full scan.
Shell usage: preview by default, --apply to write, --backup PATH if enabled.
"""
import os
import plistlib
import stat
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from ufonormalizer import normalizeGLIFString, normalizePropertyList
from xTools4.modules.designspacePlus import DesignSpacePlus

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = ("Roman/RobotoDelta.designspace", "Italic/RobotoDelta-Italic.designspace")


def main():
    styles = (0, 1)  # 0 = Roman, 1 = Italic, (0, 1) = both
    onlyModified = True  # False scans every registered source in the selected styles
    createBackupZIP = False
    preflight = False  # True reports changes without offering to write them

    p = RobotoDeltaController(styles)

    p.cleanupSources(
        clearFontGuides=True,
        clearGlyphGuides=True,
        clearMarks=True,
        clearModTimes=True,
        clearEditorPreferences=True,
        clearBackgroundLayers=False,
    )
    p.normalizeSources(glifs=True, plists=True)
    p.run(onlyModified=onlyModified, createBackupZIP=createBackupZIP, preflight=preflight)


class RobotoDeltaController:
    def __init__(self, styles):
        if type(styles) is int:
            styles = (styles,)
        if not styles or any(type(i) is not int or i not in (0, 1) for i in styles):
            raise ValueError("Select 0, 1 or (0, 1)")
        self.designs = [ROOT / "sources" / DESIGNS[i] for i in sorted(set(styles))]
        self.cleanupSources()
        self.normalizeSources(glifs=False, plists=False)

    def cleanupSources(self, *, clearFontGuides=False, clearGlyphGuides=False,
                       clearMarks=False, clearModTimes=False,
                       clearEditorPreferences=False, clearBackgroundLayers=False):
        self.fontGuides = clearFontGuides
        self.glyphGuides = clearGlyphGuides
        self.marks = clearMarks
        self.backgrounds = clearBackgroundLayers
        self.dropKeys = set()
        if clearModTimes:
            self.dropKeys.add("org.unifiedfontobject.normalizer.modTimes")
        if clearEditorPreferences:
            self.dropKeys.update(EDITOR_KEYS)

    def normalizeSources(self, *, glifs=True, plists=True):
        self.glifs = glifs
        self.plists = plists

    def run(self, preflight=False, createBackupZIP=True, onlyModified=True):
        run(self, preflight, createBackupZIP, onlyModified)


EDITOR_KEYS = {
    "com.typemytype.glyphBuilder.lastSavedFileName",
    "com.defcon.sortDescriptor",
}


def checked(parent, name):
    path = parent / name
    if not path.is_relative_to(parent) or path.resolve() != path:
        raise ValueError(f"Unexpected path or symlink: {path}")
    return path


def signature(node):
    # Preserve child order within outlines, contours, libs and repeated tags.
    text = node.text if not len(node) else (node.text or "").strip()
    return node.tag, dict(node.attrib), text, tuple(map(signature, node))


def glyph_signature(root):
    # An empty outline is equivalent to an absent outline.
    elements = [e for e in root
        if not (e.tag == "outline"
            and not len(e)
            and not e.attrib
            and not (e.text or "").strip())]
    return dict(root.attrib), [signature(e) for e in sorted(elements, key=lambda e: e.tag)]


def glif(raw, counts, options):
    if b"<!--" in raw or b"<![CDATA" in raw:
        raise ValueError("Unexpected GLIF markup")
    root = ET.fromstring(raw)
    changed = False
    if options.glyphGuides:
        for guide in root.findall("guideline"):
            root.remove(guide)
            counts["glyph guides"] += 1
            changed = True
    data = root.find("lib/dict")
    if options.marks and data is not None:
        for key, value in zip(data[::2], data[1::2]):
            if key.text == "public.markColor":
                data.remove(key)
                data.remove(value)
                if not len(data):
                    root.remove(root.find("lib"))
                counts["marks"] += 1
                changed = True
                break
    if not options.glifs:
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) if changed else raw
    out = normalizeGLIFString(ET.tostring(root) if changed else raw).encode()
    if out != raw and glyph_signature(root) != glyph_signature(ET.fromstring(out)):
        raise ValueError("GLIF normalization would alter data")
    return out


def plist(raw, name, counts, options, layers):
    data = plistlib.loads(raw)
    if not options.plists:
        before = plistlib.dumps(data)
    if name == "layercontents.plist":
        data = layers
    if name == "lib.plist":
        for key in options.dropKeys.intersection(data):
            del data[key]
            counts["font lib entries"] += 1
    if name == "fontinfo.plist" and options.fontGuides:
        counts["font guides"] += len(data.pop("guidelines", []))
    if not options.plists:
        return raw if before == plistlib.dumps(data) else plistlib.dumps(data, sort_keys=False)
    out = normalizePropertyList(data).encode()
    if plistlib.dumps(data) != plistlib.dumps(plistlib.loads(out)):
        raise ValueError("Plist normalization would alter data")
    return out


def gitCandidates(designs):
    """Return existing changed paths only. Never fall back to a full scan."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        try:
            return subprocess.check_output(
                ["/usr/bin/git", "--no-optional-locks", *args],
                cwd=ROOT, env=env, stderr=subprocess.PIPE)
        except (OSError, subprocess.CalledProcessError) as error:
            detail = getattr(error, "stderr", None)
            raise RuntimeError("Cannot read Git status: " +
                               (os.fsdecode(detail) if detail else str(error))) from error

    if Path(os.fsdecode(git("rev-parse", "--show-toplevel")).rstrip("\n")).resolve() != ROOT:
        raise RuntimeError("Place this script in the repository's tools directory.")
    folders = [d.parent.relative_to(ROOT).as_posix() for d in designs]
    # NUL delimiters preserve spaces. Renames appear as deletion + addition.
    status = git("status", "--porcelain=v1", "-z", "--no-renames",
                 "--untracked-files=all", "--", *folders)
    paths = defaultdict(set)
    staged = 0
    for entry in status.split(b"\0"):
        if not entry:
            continue
        xy = entry[:2]
        path = ROOT / os.fsdecode(entry[3:])
        if b"U" in xy or xy in (b"AA", b"DD"):
            raise RuntimeError(f"Resolve the Git conflict first: {path}")
        if path.suffix not in (".glif", ".plist") or not path.is_file() or path.is_symlink():
            continue
        staged += xy[:1] not in (b" ", b"?")
        paths[path.parent].add(path.name)
    print(f"Git found {sum(map(len, paths.values()))} candidates. Layer removal is disabled.")
    if staged:
        print(f"{staged} candidates have staged changes. Review and re-stage edits after cleanup.")
    return dict(paths)


def scan(design, changes, options, candidates=None):
    counts = Counter()

    if candidates is not None:
        affected = {folder if folder.suffix == ".ufo" else folder.parent for folder in candidates}
        if not any(design.parent in ufo.parents for ufo in affected):
            return counts

    def process(path, raw=None):
        if candidates is not None and path.name not in candidates.get(path.parent, ()):
            return
        if raw is None:
            raw = path.read_bytes()
        try:
            if path.suffix == ".glif":
                counts["GLIFs"] += 1
                out = glif(raw, counts, options)
            else:
                out = plist(raw, path.name, counts, options, kept)
        except Exception as error:
            raise RuntimeError(f"{path}: {error}") from error
        if raw != out:
            changes[path] = raw, out
            counts["changed files"] += 1

    project = DesignSpacePlus(str(design))
    if project.default is None:
        raise ValueError(f"No default source in {design}")
    sources = {}
    for source in project.document.sources:
        ufo = checked(design.parent, source.filename)
        sources.setdefault(ufo, set()).add(source.layerName)
    for ufo, required in sources.items():
        if candidates is not None and ufo not in affected:
            continue
        manifest = checked(ufo, "layercontents.plist")
        original = manifest.read_bytes()
        layers = plistlib.loads(original)
        if not layers or len(dict(layers)) != len(layers) or len({d for _, d in layers}) != len(layers):
            raise ValueError(f"Invalid layer manifest in {ufo}")
        if required - {None} - set(dict(layers)):
            raise ValueError(f"Missing source layer in {ufo}")
        kept = []
        for name, directory in layers:
            if candidates is not None or not options.backgrounds or name not in ("background", "public.background"):
                kept.append([name, directory])
                continue
            if name in required or directory != "glyphs.background":
                raise ValueError(f"Protected or nonstandard background in {ufo}")
            folder = checked(ufo, directory)
            files = plistlib.loads(checked(folder, "contents.plist").read_bytes())
            expected = set(files.values()) | {"contents.plist"}
            if (folder / "layerinfo.plist").exists():
                expected.add("layerinfo.plist")
            if (any(not f.endswith(".glif") for f in files.values())
                    or {p.name for p in folder.iterdir()} != expected):
                raise ValueError(f"Unexpected or missing background files in {folder}")
            for filename in sorted(expected):
                path = checked(folder, filename)
                changes[path] = path.read_bytes(), None
                counts["changed files"] += 1
            counts["background layers"] += 1
            counts["background glyphs"] += len(files)
        counts["UFOs"] += 1
        process(manifest, original)
        for name in ("fontinfo", "lib", "groups", "kerning", "metainfo"):
            if candidates is not None and name + ".plist" not in candidates.get(ufo, ()):
                continue
            path = checked(ufo, name + ".plist")
            if path.exists():
                process(path)
        for _, directory in kept:
            folder = checked(ufo, directory)
            if candidates is not None and folder not in candidates:
                continue
            contents = checked(folder, "contents.plist")
            raw = contents.read_bytes()
            process(contents, raw)
            info = checked(folder, "layerinfo.plist")
            if info.exists():
                process(info)
            if not (options.glifs or options.marks or options.glyphGuides):
                continue
            filenames = plistlib.loads(raw).values()
            if candidates is not None:
                filenames = sorted(candidates[folder].intersection(filenames))
            for filename in filenames:
                if Path(filename).name != filename or not filename.endswith(".glif"):
                    raise ValueError(f"Invalid GLIF path in {contents}")
                path = folder / filename
                if path.is_symlink():
                    raise ValueError(f"Symlink: {path}")
                process(path)
        if candidates is not None:
            continue
        declared = {directory for _, directory in layers}
        for folder in ufo.glob("glyphs.*"):
            if folder.name not in declared:
                print("Leaving undeclared directory untouched:", folder)
    print(design.parent.name, dict(counts))
    return counts


def replace(path, data):
    mode = stat.S_IMODE(path.stat().st_mode)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temp.chmod(mode)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def chooseBackup(styles):
    from AppKit import NSModalResponseOK, NSSavePanel
    panel = NSSavePanel.savePanel()
    panel.setTitle_("Save original Roboto Delta sources")
    panel.setMessage_("Choose a new ZIP file for the originals. Cancel stops the cleanup.")
    panel.setAllowedFileTypes_(["zip"])
    panel.setCanCreateDirectories_(True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    style = styles.replace(" and ", "-")
    panel.setNameFieldStringValue_(f"RobotoDelta-{style}-{stamp}.zip")
    if panel.runModal() != NSModalResponseOK:
        return None
    return Path(panel.URL().path())


def writeBackup(backup, changes):
    if backup.suffix.lower() != ".zip" or any(
            part.lower().endswith(".ufo") for part in backup.resolve().parts):
        raise ValueError("Choose a .zip file outside the UFO packages.")
    # Exclusive creation protects previous backups, even on a name collision.
    with backup.open("xb") as stream:
        try:
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
                for path, (raw, _) in changes.items():
                    archive.writestr(path.relative_to(ROOT).as_posix(), raw)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            backup.unlink(missing_ok=True)
            raise
    print("Saved original files to", backup)


def apply(changes):
    written = []
    try:
        for path, (raw, out) in changes.items():
            if path.is_symlink() or path.read_bytes() != raw:
                raise RuntimeError(f"File changed during scan: {path}")
            if out is None:
                path.unlink()
            else:
                replace(path, out)
            written.append(path)
        for folder in {p.parent for p in written if changes[p][1] is None}:
            folder.rmdir()
    except BaseException:
        for path in reversed(written):
            raw, out = changes[path]
            if out is None and not path.exists():
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(raw)
            elif path.exists() and path.read_bytes() == out:
                replace(path, raw)
        raise
    print(f"Updated {len(written)} items. Review the Git diff before committing.")


def run(options, preflight, createBackupZIP, onlyModified):
    styles = " and ".join(d.parent.name for d in options.designs)
    try:
        from mojo.roboFont import AllFonts
    except ImportError:
        AllFonts = None
    if AllFonts:
        for font in AllFonts():
            if font.path and Path(font.path).resolve().is_relative_to(ROOT / "sources"):
                raise RuntimeError("Close Roboto Delta sources before running.")
    candidates = gitCandidates(options.designs) if onlyModified else None
    changes = {}
    total = Counter()
    for design in options.designs:
        print("Scanning", design)
        total.update(scan(design, changes, options, candidates))
    if candidates is not None:
        print(f"{len(changes)} files need cleanup. Git staging is unchanged.")
    if not changes:
        print("No changes needed.")
        return
    if preflight:
        print("Preview only.")
        return
    if AllFonts:
        from AppKit import NSAlert, NSAlertSecondButtonReturn
        backupNote = ("Choose a new backup ZIP location next." if createBackupZIP
                      else "No backup ZIP will be created.")
        alert = NSAlert.alloc().init()
        scope = "Git changes only" if onlyModified else "Full scan"
        alert.setMessageText_(f"{scope} — update {len(changes)} items in {styles}?")
        alert.setInformativeText_(
            f"{ROOT}\n\nRemove {total['font guides']} font guides, "
            f"{total['glyph guides']} glyph guides, {total['marks']} marks and "
            f"{total['font lib entries']} font lib entries.\n"
            f"Delete {total['background layers']} background layers "
            f"({total['background glyphs']} glyphs).\n"
            f"Normalize GLIFs = {options.glifs}, plists = {options.plists}.\n"
            f"Close Fontra and other source editors first. {backupNote}")
        alert.addButtonWithTitle_("Cancel")
        alert.addButtonWithTitle_("Continue…" if createBackupZIP else "Apply")
        if alert.runModal() != NSAlertSecondButtonReturn:
            return
        if createBackupZIP:
            while True:
                backup = chooseBackup(styles)
                if backup is None:
                    print("Cancelled. No sources changed.")
                    return
                try:
                    writeBackup(backup, changes)
                    break
                except (OSError, ValueError) as error:
                    warning = NSAlert.alloc().init()
                    warning.setMessageText_("Could not save the backup")
                    warning.setInformativeText_(f"{error}\nChoose a new filename or location.")
                    warning.runModal()
    else:
        import argparse
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--backup", type=Path, help="New ZIP file for originals")
        args = parser.parse_args()
        if not args.apply:
            print("Preview only.")
            return
        if createBackupZIP != bool(args.backup):
            parser.error("Supply --backup PATH exactly when createBackupZIP is enabled")
        if args.backup:
            writeBackup(args.backup.expanduser(), changes)
    apply(changes)


if __name__ == "__main__":
    main()
