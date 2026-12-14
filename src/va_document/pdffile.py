"""シートごとに組んだ結果を、1つの PDF にまとめる（Ver500。`検討_VA_Tableの統合_設計書.md` の3.2）。テキスト（pdfwriter.py）と
テーブル（table\\pdfwriter.py）の書き出しは、どちらもここを通る。

・ページを描くのは、シートの種類ごとの部分（pdfwriter.TextPart・table.pdfwriter.TablePart）が行う。部分が持つのは、
  ページの数 count と、begin(c, fonts, highlight, images)・page_size(k)・draw_page(c, k, 印字する番号, 総数)・
  insert_images(pages, store)。ここでは、1つの PDF に続けて描かせ、画像・文書情報・識別子を仕上げる。
・識別子（トレーラーの /ID）の2つとも「VAMD:<文書ID>:<版>:<シート番号><T か G><ページ数>,…」にする（例：
  VAMD:K7Q29XMD:000003:1T3,2G1,3T1）。開き直すときに、どのページがどのシートかを知るためである。実名・シートの名前は
  入れない。シートの部分のない識別子（Ver440 までの PDF）は、シート1つ（テキスト）とみなす。
・画像・図は、文書全体で1つの番号の並びとし、画像の辞書に番号の目印 /VAMDImage を入れる（ImageStore）。中身が同じ画像は、
  1つだけ入れる。開き直すときは、この番号で、構文ファイルの [IMAGE 番号] と結び直す（read_images）。
"""
import io
import re
import zlib

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, ByteStringObject, DecodedStreamObject, DictionaryObject, NameObject, \
    NumberObject, StreamObject
from reportlab.pdfgen import canvas

from .doctypes import TABLE_SHEET, TEXT_SHEET
from .files import replace_files
from .images import Picture

ID_PREFIX = "VAMD"
IMAGE_KEY = "VAMDImage"         # 画像の辞書に入れる、画像の番号の目印
KIND_CODES = {TEXT_SHEET: "T", TABLE_SHEET: "G"}        # 識別子の中の、シートの種類の字
_SHEET_RE = re.compile(r"([1-9][0-9]*)([TG])([0-9]+)")


def page_numbers(counts, continued=True):
    """シートごとのページ数から、シートごとの (最初のページに印字する番号, 総数) を返す。continued（ページ番号連続）が真なら
    全シートの通し、偽ならシートごとに 1 から。"""
    total = sum(counts)
    return [(sum(counts[:k]) + 1, total) if continued else (1, n) for k, n in enumerate(counts)]


def build(parts, doc_id=None, version=None, fonts=None, highlight=False, images=None, numbers=None, sheets=None):
    """parts（シートごとの部分。順番どおり）を1つの PDF にし、バイト列で返す（メモリの中で作る。文章を一時ファイルに
    書かない）。numbers は page_numbers の結果（None なら通し）。sheets は識別子に入れる [(シート番号, 種類)]（parts と
    同じ順。None なら入れない）。"""
    images = images or {}
    counts = [p.count for p in parts]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=parts[0].page_size(0), invariant=1)
    for part, (first, total) in zip(parts, numbers or page_numbers(counts)):
        part.begin(c, fonts, highlight, images)
        for k in range(part.count):
            c.setPageSize(part.page_size(k))
            part.draw_page(c, k, first + k, total)
            c.showPage()
    c.save()
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(buf.getvalue())))
    store, pages, at = ImageStore(writer, images), list(writer.pages), 0
    for part in parts:
        part.insert_images(pages[at:at + part.count], store)
        at += part.count
    store.mark()
    _clean_and_mark(writer, doc_id, version,
                    [(number, kind, n) for (number, kind), n in zip(sheets, counts)] if sheets else None)
    for page in writer.pages:
        page.compress_content_streams()
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _clean_and_mark(writer, doc_id, version, sheets):
    """文書情報（pypdf が足す作成ソフトの名前も）と XMP を取り除き、識別子を入れる。"""
    writer.metadata = None
    if "/Metadata" in writer._root_object:
        del writer._root_object["/Metadata"]
    if doc_id is not None:
        text = f"{ID_PREFIX}:{doc_id}:{int(version):06d}"
        if sheets:
            text += ":" + ",".join(f"{number}{KIND_CODES[kind]}{n}" for number, kind, n in sheets)
        first = text.encode("ascii")
        writer._ID = ArrayObject([ByteStringObject(first), ByteStringObject(first)])


def write(data, path):
    """PDF のバイト列を書き出す。"""
    replace_files([(path, data)])


# ---------- 識別子 ----------

def _id_parts(path):
    """識別子を「:」で分けたもの。VA Document の識別子でなければ None。"""
    ids = PdfReader(str(path)).trailer.get("/ID")
    if not ids:
        return None
    try:
        first = ids.get_object()[0].get_object()
        raw = first.original_bytes if hasattr(first, "original_bytes") else bytes(first)
        parts = raw.decode("ascii").split(":")
        int(parts[2])
    except (ValueError, UnicodeDecodeError, IndexError, TypeError):
        return None
    return parts if parts[0] == ID_PREFIX and len(parts) in (3, 4) else None


def read_id(path):
    """PDF の識別子から (文書ID, 版) を読み出す。VA Documentの識別子でなければ None を返す。"""
    parts = _id_parts(path)
    return (parts[1], int(parts[2])) if parts else None


def page_count(path):
    return len(PdfReader(str(path)).pages)


def read_sheets(path):
    """PDF の識別子から、シートの [(シート番号, 種類, ページ数)]（PDF の中の順）を読み出す。シートの部分がなければ（Ver440 まで
    の PDF）None。"""
    parts = _id_parts(path)
    if not parts or len(parts) < 4:
        return None
    kinds = {code: kind for kind, code in KIND_CODES.items()}
    found = [_SHEET_RE.fullmatch(s) for s in parts[3].split(",")]
    return [(int(m.group(1)), kinds[m.group(2)], int(m.group(3))) for m in found] if all(found) else None


# ---------- 画像 ----------

def _image_object(pic):
    """Picture を画像の辞書（ストリーム）にする。JPEG はバイトのまま（DCTDecode）入れ、ほかは画素を Flate で入れる
    （images.py で、色は RGB か灰色、透過なしにしてある）。"""
    with Image.open(io.BytesIO(pic.data)) as im:
        jpeg = im.format == "JPEG"
        gray = im.mode == "L"
        if not jpeg:
            raw = im.convert("L" if gray else "RGB").tobytes()
        width, height = im.size
    s = StreamObject()
    s._data = pic.data if jpeg else zlib.compress(raw, 9)
    s.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(width), NameObject("/Height"): NumberObject(height),
        NameObject("/ColorSpace"): NameObject("/DeviceGray" if gray else "/DeviceRGB"),
        NameObject("/BitsPerComponent"): NumberObject(8),
        NameObject("/Filter"): NameObject("/DCTDecode" if jpeg else "/FlateDecode"),
    })
    return s


def num(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


class ImageStore:
    """PDF に入れる画像。同じ番号の画像を2か所に置いたときは、同じ画像を1つだけ入れて2か所から使う。中身が同じ画像を別の番号で
    入れたときも1つにまとめ、目印は番号の配列（[1 2]）にする。"""

    def __init__(self, writer, images):
        self.writer, self.images = writer, images
        self._refs, self._numbers, self._by_data = {}, {}, {}

    def ref(self, number):
        """番号の画像の参照（データがなければ None）。"""
        pic = self.images.get(number)
        if pic is None:
            return None
        if number not in self._refs:
            ref = self._by_data.get(pic.data)
            if ref is None:
                ref = self._by_data[pic.data] = self.writer._add_object(_image_object(pic))
            self._refs[number] = ref
            self._numbers.setdefault(ref.idnum, (ref, []))[1].append(number)
        return self._refs[number]

    def put(self, page, items, under=False):
        """ページに画像を置く。items は [(参照, 左, 下, 幅, 高さ, 切る範囲の命令)]（ポイント。y は下から）。under が真なら、
        ページの字・罫線の下に敷き、偽なら上に重ねる。"""
        if not items:
            return
        res = DictionaryObject(page["/Resources"].get_object())     # ほかのページと共有していても、このページだけ
        xo = DictionaryObject(res.get("/XObject", DictionaryObject()).get_object())
        ops = []
        for ref, x, y, w, h, clip in items:
            name = f"/VAMDImg{ref.idnum}"
            xo[NameObject(name)] = ref
            ops.append(f"q {clip}{num(w)} 0 0 {num(h)} {num(x)} {num(y)} cm {name} Do Q")
        res[NameObject("/XObject")] = xo
        page[NameObject("/Resources")] = res
        drawn = b"q\n" + page.get_contents().get_data() + b"\nQ\n"
        placed = "\n".join(ops).encode("ascii") + b"\n"
        content = DecodedStreamObject()
        content.set_data(placed + drawn if under else drawn + placed)
        page[NameObject("/Contents")] = self.writer._add_object(content)

    def mark(self):
        """画像の辞書に、番号の目印を入れる（すべて置いた後に、1度だけ呼ぶ）。"""
        for ref, ns in self._numbers.values():
            ref.get_object()[NameObject("/" + IMAGE_KEY)] = (
                NumberObject(ns[0]) if len(ns) == 1 else ArrayObject(NumberObject(n) for n in ns))


def placed_images(page):
    """pdfplumber の1ページにある、番号の目印のある画像の [(番号のリスト, (左, 上, 右, 下))]（上から）。番号が2つ以上なのは、中身が
    同じ画像を、別の番号でも入れたとき（ImageStore）。"""
    out = []
    for im in page.images:
        val = im["stream"].attrs.get(IMAGE_KEY)
        if val is not None:
            out.append(([int(n) for n in val] if isinstance(val, list) else [int(val)], (im["x0"], im["top"], im["x1"], im["bottom"])))
    return sorted(out, key=lambda item: (item[1][1], item[1][0]))


def take_number(numbers, used):
    """同じ画像の番号 numbers から、まだ使っていないもの（なければ最後のもの）を選び、used に足す。"""
    number = next((n for n in numbers if n not in used), numbers[-1])
    used.add(number)
    return number


def read_images(path):
    """VA Documentの PDF から、番号の目印（/VAMDImage）のある画像を取り出し、{番号: Picture} を返す。取り出した
    データは作り直さない（JPEG を保存のたびに作り直すと、画質が落ちていくため。入れるときに付加情報を除いてある）。"""
    out, seen = {}, set()
    for page in PdfReader(str(path)).pages:
        res = page.get("/Resources")
        xo = res.get_object().get("/XObject") if res is not None else None
        if not xo:
            continue
        for ref in xo.get_object().values():
            try:
                obj = ref.get_object()
                key = getattr(ref, "idnum", id(obj))
                if key in seen or obj.get("/Subtype") != "/Image" or "/" + IMAGE_KEY not in obj:
                    continue
                seen.add(key)
                val = obj["/" + IMAGE_KEY]
                ns = [int(v) for v in val] if isinstance(val, ArrayObject) else [int(val)]
                if obj.get("/Filter") == "/DCTDecode":
                    data = obj._data                # JPEG のバイトのまま
                else:
                    buf = io.BytesIO()
                    obj.decode_as_image().save(buf, "PNG")
                    data = buf.getvalue()
                pic = Picture(data, int(obj["/Width"]), int(obj["/Height"]))
            except Exception:       # 読めない画像は飛ばす（替える前と同じ）
                continue
            for n in ns:
                out.setdefault(n, pic)
    return out
