"""원본 엑셀 양식에서 실제 거래처명과 작성자 실명을 제거해 공개용 양식을 만든다."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from lxml import etree

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS = {"s": MAIN_NS}
KEEP_CLIENTS = {"본사", "기타"}


def _clear_core_props(xml_bytes: bytes) -> tuple[bytes, list[str]]:
    root = etree.fromstring(xml_bytes)
    removed: list[str] = []
    for elem in root:
        local = etree.QName(elem).localname
        if local in ("creator", "lastModifiedBy"):
            if elem.text and elem.text.strip():
                removed.append(elem.text.strip())
            elem.text = ""
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True), removed


def sanitize_corporate(template_bytes: bytes) -> bytes:
    out = io.BytesIO()
    removed_authors: list[str] = []
    with zipfile.ZipFile(io.BytesIO(template_bytes), "r") as zin, zipfile.ZipFile(
        out, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "docProps/core.xml":
                data, removed_authors = _clear_core_props(data)
            zout.writestr(info, data)
    result = out.getvalue()
    _verify_clean(result, removed_authors, expect_logo=False, expect_validations=0)
    return result


def sanitize_personal(template_bytes: bytes) -> bytes:
    out = io.BytesIO()
    removed_names: list[str] = []
    with zipfile.ZipFile(io.BytesIO(template_bytes), "r") as zin:
        ss_root = etree.fromstring(zin.read("xl/sharedStrings.xml"))
        si_elems = ss_root.findall("s:si", NS)
        s2_root = etree.fromstring(zin.read("xl/worksheets/sheet2.xml"))

        # 목록 시트 E열(2행~)의 실제 거래처명을 가상 이름으로 바꾼다.
        client_seq = 0
        for cell in s2_root.findall(".//s:sheetData/s:row/s:c", NS):
            ref = cell.attrib.get("r", "")
            if not ref.startswith("E"):
                continue
            row_num = int("".join(ch for ch in ref if ch.isdigit()))
            if row_num < 2:
                continue
            cell_type = cell.attrib.get("t")
            v_elem = cell.find("s:v", NS)
            if cell_type == "s" and v_elem is not None and v_elem.text is not None:
                idx = int(v_elem.text)
                si = si_elems[idx]
                original = "".join(si.itertext())
                if "".join(original.split()) in KEEP_CLIENTS or not original.strip():
                    continue
                client_seq += 1
                removed_names.append(original)
                for child in list(si):
                    si.remove(child)
                t_elem = etree.SubElement(si, f"{{{MAIN_NS}}}t")
                t_elem.text = f"가상거래처 {client_seq:02d}"
            elif cell_type == "inlineStr":
                is_elem = cell.find("s:is", NS)
                if is_elem is None:
                    continue
                original = "".join(is_elem.itertext())
                if "".join(original.split()) in KEEP_CLIENTS or not original.strip():
                    continue
                client_seq += 1
                removed_names.append(original)
                for child in list(is_elem):
                    is_elem.remove(child)
                t_elem = etree.SubElement(is_elem, f"{{{MAIN_NS}}}t")
                t_elem.text = f"가상거래처 {client_seq:02d}"

        new_ss = etree.tostring(ss_root, xml_declaration=True, encoding="UTF-8", standalone=True)
        new_s2 = etree.tostring(s2_root, xml_declaration=True, encoding="UTF-8", standalone=True)

        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == "xl/sharedStrings.xml":
                    data = new_ss
                elif info.filename == "xl/worksheets/sheet2.xml":
                    data = new_s2
                elif info.filename == "docProps/core.xml":
                    data, authors = _clear_core_props(data)
                    removed_names.extend(authors)
                zout.writestr(info, data)

    result = out.getvalue()
    _verify_clean(result, removed_names, expect_logo=True, expect_validations=4)
    return result


def _verify_clean(
    xlsx_bytes: bytes,
    forbidden: list[str],
    *,
    expect_logo: bool,
    expect_validations: int,
) -> None:
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        names = set(zf.namelist())
        if expect_logo and (
            "xl/drawings/vmlDrawing1.vml" not in names or "xl/media/image1.png" not in names
        ):
            raise RuntimeError("바닥글 로고가 유실되었습니다.")
        if expect_validations > 0:
            s1 = etree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
            x14_ns = {"x14": "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"}
            dvs = s1.findall(".//x14:dataValidation", x14_ns)
            if len(dvs) != expect_validations:
                raise RuntimeError(f"드롭다운 개수 불일치: {len(dvs)} != {expect_validations}")
        for fname in names:
            if not fname.endswith(".xml"):
                continue
            text = zf.read(fname).decode("utf-8", errors="ignore")
            for secret in forbidden:
                if secret and secret in text:
                    raise RuntimeError(f"민감 문자열이 남아 있습니다: {fname}")


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    src_dir = repo_root / "private" / "templates"
    out_dirs = [
        repo_root / "private" / "templates",
        repo_root / "backend" / ".local" / "storage" / "templates",
    ]

    corp_src = src_dir / "corporate-original.xlsx"
    pers_src = src_dir / "personal-original.xlsx"
    if not corp_src.exists() or not pers_src.exists():
        raise FileNotFoundError("private/templates/에 원본 양식 파일이 없습니다.")

    corp_clean = sanitize_corporate(corp_src.read_bytes())
    pers_clean = sanitize_personal(pers_src.read_bytes())

    for out_dir in out_dirs:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "corporate-log.xlsx").write_bytes(corp_clean)
        (out_dir / "personal-expense.xlsx").write_bytes(pers_clean)

    print("공개용 양식 생성 완료:")
    for out_dir in out_dirs:
        print(f"  - {out_dir / 'corporate-log.xlsx'} ({len(corp_clean)} bytes)")
        print(f"  - {out_dir / 'personal-expense.xlsx'} ({len(pers_clean)} bytes)")


if __name__ == "__main__":
    main()
