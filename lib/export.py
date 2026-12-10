"""Real SVG-to-PDF/PNG export with recorded dependency fallbacks."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import struct
import subprocess
import time
import re
import xml.etree.ElementTree as ET


def _run(command, timeout=180):
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if proc.returncode:
        raise RuntimeError(f"{Path(command[0]).name} exited {proc.returncode}: {proc.stderr.decode('utf-8', errors='replace')[:600]}")
    return proc.stdout


def _check(name, ok, detail="", warn=False):
    return {"check": name, "result": "pass" if ok else ("warn" if warn else "fail"), "detail": str(detail)}


def _length_px(value):
    """Convert an SVG absolute length to CSS px; relative percentages stay unknown."""
    if value is None:
        return None
    match = re.fullmatch(r"\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))(px|pt|pc|mm|cm|in|q)?\s*", str(value), re.IGNORECASE)
    if not match:
        return None
    number, unit = float(match.group(1)), (match.group(2) or "px").lower()
    factor = {"px": 1.0, "pt": 96 / 72, "pc": 16.0, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96.0, "q": 96 / 101.6}[unit]
    return number * factor


def _svg_geometry(root):
    view_box = [float(v) for v in re.split(r"[\s,]+", root.get("viewBox", "").strip()) if v]
    if len(view_box) != 4 or view_box[2] <= 0 or view_box[3] <= 0:
        view_box = None
    width, height = _length_px(root.get("width")), _length_px(root.get("height"))
    if view_box:
        if width is None and height is not None:
            width = height * view_box[2] / view_box[3]
        elif height is None and width is not None:
            height = width * view_box[3] / view_box[2]
        elif width is None and height is None:
            width, height = view_box[2], view_box[3]
    return width, height, view_box


def _svg_size(path: Path):
    try:
        width, height, _ = _svg_geometry(ET.parse(path).getroot())
        return (width, height) if width is not None and height is not None else None
    except Exception:
        return None


def _stamp_png_dpi(path: Path, dpi):
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.load()
            image.save(path, dpi=(dpi, dpi))
    except Exception:
        pass


def _inspect_pdf(path: Path, timeout=60):
    checks = []
    valid = path.is_file() and path.stat().st_size > 500 and path.read_bytes()[:5] == b"%PDF-"
    checks.append(_check("PDF opens at container level", valid, f"{path.name}, {path.stat().st_size if path.exists() else 0} bytes"))
    if not valid:
        return checks
    try:
        import fitz
        with fitz.open(str(path)) as document:
            checks.append(_check("PDF page parse", len(document) > 0, f"pages={len(document)}"))
            embedded = []
            for page in document:
                for font in page.get_fonts(full=True):
                    xref, basefont = font[0], font[3]
                    try:
                        extracted = document.extract_font(xref)
                        embedded.append({"font": basefont, "embedded": bool(extracted and extracted[-1])})
                    except Exception:
                        embedded.append({"font": basefont, "embedded": None})
            if embedded:
                checks.append(_check("PDF fonts embedded", all(f["embedded"] for f in embedded), json.dumps(embedded, ensure_ascii=False)))
    except ImportError:
        pdffonts = shutil.which("pdffonts")
        if pdffonts:
            try:
                text = _run([pdffonts, str(path)], timeout=timeout).decode("utf-8", errors="replace")
                lines = [line for line in text.splitlines()[2:] if line.strip()]
                checks.append(_check("PDF fonts embedded", bool(lines) and all(" yes " in f" {line} " for line in lines), "\n".join(lines[:20])))
            except Exception as exc:
                checks.append(_check("PDF fonts embedded", False, str(exc), warn=True))
        else:
            checks.append({"check": "PDF fonts embedded", "result": "not_checked", "detail": "Neither pymupdf nor pdffonts is available."})
    except Exception as exc:
        checks.append(_check("PDF page parse", False, f"{type(exc).__name__}: {exc}"))
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            text = _run([pdftotext, str(path), "-"], timeout=timeout).decode("utf-8", errors="replace").strip()
            checks.append(_check("PDF text remains selectable", bool(text), f"extracted_characters={len(text)}"))
        except Exception as exc:
            checks.append(_check("PDF text remains selectable", False, str(exc), warn=True))
    return checks


def _inspect_png(path: Path, dpi, expected=None):
    checks = []
    valid = path.is_file() and path.stat().st_size > 1024 and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    checks.append(_check("PNG exists and exceeds 1 KB", valid, f"{path.name}, {path.stat().st_size if path.exists() else 0} bytes"))
    if not valid:
        return checks
    try:
        from PIL import Image, ImageChops
        with Image.open(path) as image:
            image.load()
            width, height = image.size
            rgb = image.convert("RGB")
            difference = ImageChops.difference(rgb, Image.new("RGB", rgb.size, "white"))
            nonblank = difference.getbbox() is not None
            checks.append(_check("PNG preview is non-blank", nonblank, f"size={width}x{height}, mode={image.mode}"))
            checks.append(_check("PNG color space is inspectable", image.mode in ("RGB", "RGBA", "L", "LA", "P"), f"mode={image.mode}"))
            dpi_value = image.info.get("dpi")
            matches = expected is None or (abs(width - expected[0]) <= 2 and abs(height - expected[1]) <= 2)
            checks.append(_check("PNG raster matches requested DPI scale", matches, f"requested_dpi={dpi}; raster={width}x{height}; expected={expected}; metadata_dpi={dpi_value}"))
    except ImportError:
        data = path.read_bytes()
        width, height = struct.unpack(">II", data[16:24])
        checks.append({"check": "PNG preview is non-blank", "result": "not_checked", "detail": f"Pillow unavailable; PNG size={width}x{height}"})
    except Exception as exc:
        checks.append(_check("PNG raster validation", False, f"{type(exc).__name__}: {exc}"))
    return checks


def _inspect_eps(path: Path):
    try:
        data = path.read_bytes()[:4096] if path.is_file() else b""
        header_ok = data.startswith(b"%!PS-Adobe")
        bounding = re.search(rb"%%BoundingBox:\s*[-+\d.]+\s+[-+\d.]+\s+[-+\d.]+\s+[-+\d.]+", data)
        valid = header_ok and bool(bounding) and path.stat().st_size > 500
        return _check("EPS is a real vector PostScript file", valid, f"{path.name}, {path.stat().st_size if path.exists() else 0} bytes; bounding_box={bounding.group(0).decode('ascii') if bounding else None}")
    except Exception as exc:
        return _check("EPS is a real vector PostScript file", False, f"{type(exc).__name__}: {exc}")


def _inspect_tiff(path: Path, expected_size=None, color_space="RGB"):
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.load()
            expected_mode = "CMYK" if str(color_space).upper() == "CMYK" else "RGB"
            size_ok = expected_size is None or image.size == expected_size
            dpi = image.info.get("dpi")
            checks = [_check("TIFF opens and matches the source raster", image.format == "TIFF" and size_ok, f"size={image.size}; expected={expected_size}; mode={image.mode}; dpi={dpi}; bytes={path.stat().st_size}"), _check("TIFF color space matches the request", image.mode == expected_mode, f"requested={expected_mode}; actual={image.mode}")]
            return checks
    except ImportError:
        return [{"check": "TIFF validation", "result": "not_checked", "detail": "Pillow is unavailable; the export attempt records whether conversion failed."}]
    except Exception as exc:
        return [_check("TIFF opens and matches the source raster", False, f"{type(exc).__name__}: {exc}")]


def _svg_publication_measurements(svg_path: Path, preset=None):
    """Measure physical typography/strokes after unit and viewBox conversion."""
    try:
        root = ET.parse(svg_path).getroot()
        width, height, view_box = _svg_geometry(root)
        scale_x = width / view_box[2] if view_box and width is not None else 1.0
        scale_y = height / view_box[3] if view_box and height is not None else 1.0
        scale = min(scale_x, scale_y)
        font_sizes, line_widths = [], []
        for element in root.iter():
            declarations = element.get("style", "")
            stroke_value = re.search(r"(?:^|;)\s*stroke\s*:\s*([^;]+)", declarations)
            stroke = (stroke_value.group(1).strip() if stroke_value else element.get("stroke", "")).lower()
            for key, target in (("font-size", font_sizes), ("stroke-width", line_widths)):
                # Inline CSS wins over the presentation attribute; never measure both.
                styled = re.search(r"(?:^|;)\s*" + key + r"\s*:\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:px|pt|pc|mm|cm|in|q)?)", declarations, re.IGNORECASE)
                raw = styled.group(1) if styled else element.get(key)
                physical_px = _length_px(raw)
                if physical_px is None or physical_px <= 0:
                    continue
                if key == "stroke-width" and stroke == "none":
                    continue
                target.append(physical_px * 0.75 * scale)
        min_font = min(font_sizes) if font_sizes else None
        min_line = min(line_widths) if line_widths else None
        width_mm = width / 96 * 25.4 if width is not None else None
        detail = {"minimum_font_pt": min_font, "minimum_line_pt": min_line, "width_mm": width_mm, "viewBox_scale": [scale_x, scale_y], "preset": (preset or {}).get("name")}
        checks = [{"check": "SVG publication parameters measured", "result": "pass" if min_font is not None else "not_checked", "detail": json.dumps(detail)}]
        if preset:
            enforce = preset.get("enforce", True)
            for label, actual, threshold in (("font size", min_font, preset.get("min_font_pt")), ("line width", min_line, preset.get("min_line_pt"))):
                if threshold is not None:
                    if actual is None:
                        result = "not_checked"
                    else:
                        ok = actual + 1e-9 >= float(threshold)
                        result = "pass" if ok else ("fail" if enforce else "warn")
                    checks.append({"check": f"Journal preset minimum {label}", "result": result, "detail": f"actual={actual} pt; minimum={threshold} pt; preset={preset.get('name')}"})
            if preset.get("width_mm") is not None:
                matches = width_mm is not None and abs(width_mm - float(preset["width_mm"])) <= 0.5
                checks.append({"check": "Journal preset target width", "result": "pass" if matches else "warn", "detail": f"actual={width_mm} mm; target={preset['width_mm']} mm; adjust graph.canvas if the target is mandatory"})
        return checks
    except Exception as exc:
        return [_check("SVG publication parameters measured", False, f"{type(exc).__name__}: {exc}")]


def export_figure(svg_path: Path, pdf_path: Path, png_path: Path, dpi=200, deadline=None, formats=None, preset=None, color_space="RGB", eps_path=None, tiff_path=None):
    requested = {str(value).lower().lstrip(".") for value in (formats or ("svg", "pdf", "png"))}
    requested = {"svg", "pdf", "png"} | {"tiff" if value == "tif" else value for value in requested}
    color_space = str(color_space or "RGB").upper()
    checks, attempts = [], []
    extras = {}
    pdf_done, png_done = False, False
    def expired():
        return deadline is not None and time.monotonic() >= deadline
    def remaining():
        return max(0.1, min(180, deadline - time.monotonic())) if deadline is not None else 180
    svg_size = _svg_size(svg_path)
    expected_png = (round(svg_size[0] * dpi / 96), round(svg_size[1] * dpi / 96)) if svg_size else None
    if expired():
        return {"pdf": False, "png": False, "extras": {}, "formats": sorted(requested), "checks": [_check("PDF export", False, "Internal time budget exhausted before export."), _check("PNG export", False, "Internal time budget exhausted before export.")], "attempts": [{"renderer": "all", "result": "skipped_budget"}]}
    checks.extend(_svg_publication_measurements(svg_path, preset))
    try:
        import cairosvg
        try:
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
            pdf_done = pdf_path.exists()
            attempts.append({"renderer": "cairosvg", "target": "pdf", "result": "pass" if pdf_done else "fail"})
        except Exception as exc:
            attempts.append({"renderer": "cairosvg", "target": "pdf", "result": "fail", "detail": str(exc)})
        try:
            if expired():
                raise TimeoutError("Internal export budget exhausted before PNG rendering.")
            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), dpi=dpi, scale=dpi / 96)
            png_done = png_path.exists()
            attempts.append({"renderer": "cairosvg", "target": "png", "result": "pass" if png_done else "fail", "dpi": dpi})
        except Exception as exc:
            attempts.append({"renderer": "cairosvg", "target": "png", "result": "fail", "detail": str(exc)})
    except (ImportError, OSError) as exc:
        attempts.append({"renderer": "cairosvg", "result": "unavailable", "detail": str(exc)})
    if not pdf_done and not expired():
        rsvg = shutil.which("rsvg-convert")
        if rsvg:
            try:
                _run([rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)], timeout=remaining())
                pdf_done = pdf_path.exists()
                attempts.append({"renderer": "rsvg-convert", "target": "pdf", "result": "pass"})
            except Exception as exc:
                attempts.append({"renderer": "rsvg-convert", "target": "pdf", "result": "fail", "detail": str(exc)})
    if not pdf_done and not expired():
        office = shutil.which("libreoffice") or shutil.which("soffice")
        if office:
            try:
                _run([office, "--headless", "--convert-to", "pdf", "--outdir", str(pdf_path.parent), str(svg_path)], timeout=remaining())
                generated = pdf_path.parent / f"{svg_path.stem}.pdf"
                if generated != pdf_path and generated.exists():
                    generated.replace(pdf_path)
                pdf_done = pdf_path.exists()
                attempts.append({"renderer": "libreoffice", "target": "pdf", "result": "pass" if pdf_done else "fail"})
            except Exception as exc:
                attempts.append({"renderer": "libreoffice", "target": "pdf", "result": "fail", "detail": str(exc)})
    if not pdf_done and not expired():
        try:
            import fitz
            document = fitz.open(str(svg_path))
            pdf_bytes = document.convert_to_pdf()
            pdf_path.write_bytes(pdf_bytes)
            pdf_done = True
            attempts.append({"renderer": "pymupdf", "target": "pdf", "result": "pass"})
        except Exception as exc:
            attempts.append({"renderer": "pymupdf", "target": "pdf", "result": "unavailable", "detail": str(exc)})
    if not png_done and pdf_done and not expired():
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm:
            try:
                prefix = str(png_path.with_suffix(""))
                _run([pdftoppm, "-r", str(dpi), "-png", "-singlefile", str(pdf_path), prefix], timeout=remaining())
                generated = Path(prefix + ".png")
                if generated != png_path and generated.exists():
                    generated.replace(png_path)
                png_done = png_path.exists()
                attempts.append({"renderer": "pdftoppm", "target": "png", "result": "pass", "dpi": dpi})
            except Exception as exc:
                attempts.append({"renderer": "pdftoppm", "target": "png", "result": "fail", "detail": str(exc)})
    if not png_done and pdf_done and not expired():
        try:
            import fitz
            with fitz.open(str(pdf_path)) as document:
                pix = document[0].get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False)
                pix.save(str(png_path))
            png_done = True
            attempts.append({"renderer": "pymupdf", "target": "png", "result": "pass", "dpi": dpi})
        except Exception as exc:
            attempts.append({"renderer": "pymupdf", "target": "png", "result": "unavailable", "detail": str(exc)})
    if png_done:
        _stamp_png_dpi(png_path, dpi)
    checks.extend(_inspect_pdf(pdf_path, timeout=max(0.1, min(60, remaining()))) if pdf_done else [_check("PDF export", False, "No renderer produced a PDF; see export_attempts.")])
    checks.extend(_inspect_png(png_path, dpi, expected_png) if png_done else [_check("PNG export", False, "No renderer produced a PNG; see export_attempts.")])
    if "eps" in requested:
        eps_path = Path(eps_path) if eps_path else svg_path.with_suffix(".eps")
        eps_done = False
        if not expired():
            try:
                import cairosvg
                cairosvg.svg2eps(url=str(svg_path), write_to=str(eps_path))
                eps_done = eps_path.is_file()
                attempts.append({"renderer": "cairosvg", "target": "eps", "result": "pass" if eps_done else "fail"})
            except (ImportError, OSError) as exc:
                attempts.append({"renderer": "cairosvg", "target": "eps", "result": "unavailable", "detail": str(exc)})
            except Exception as exc:
                attempts.append({"renderer": "cairosvg", "target": "eps", "result": "fail", "detail": str(exc)})
        if not eps_done and not expired():
            rsvg = shutil.which("rsvg-convert")
            if rsvg:
                try:
                    _run([rsvg, "-f", "eps", "-o", str(eps_path), str(svg_path)], timeout=remaining())
                    eps_done = eps_path.is_file()
                    attempts.append({"renderer": "rsvg-convert", "target": "eps", "result": "pass" if eps_done else "fail"})
                except Exception as exc:
                    attempts.append({"renderer": "rsvg-convert", "target": "eps", "result": "fail", "detail": str(exc)})
        if eps_done:
            extras["eps"] = eps_path.name
            checks.append(_inspect_eps(eps_path))
        else:
            checks.append(_check("EPS export", False, "EPS was explicitly requested but no renderer produced it; see export_attempts."))
    if "tiff" in requested:
        tiff_path = Path(tiff_path) if tiff_path else svg_path.with_suffix(".tiff")
        tiff_done = False
        if png_done and not expired():
            try:
                from PIL import Image
                with Image.open(png_path) as source:
                    source.load()
                    expected_size = source.size
                    rgba = source.convert("RGBA")
                    flattened = Image.new("RGBA", source.size, "white")
                    flattened.alpha_composite(rgba)
                    converted = flattened.convert("RGB")
                    if color_space == "CMYK":
                        converted = converted.convert("CMYK")
                    converted.save(tiff_path, format="TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
                tiff_done = tiff_path.is_file()
                attempts.append({"renderer": "Pillow", "target": "tiff", "result": "pass" if tiff_done else "fail", "dpi": dpi, "color_space": color_space})
                if tiff_done:
                    extras["tiff"] = tiff_path.name
                    checks.extend(_inspect_tiff(tiff_path, expected_size, color_space))
            except ImportError as exc:
                attempts.append({"renderer": "Pillow", "target": "tiff", "result": "unavailable", "detail": str(exc)})
            except Exception as exc:
                attempts.append({"renderer": "Pillow", "target": "tiff", "result": "fail", "detail": str(exc)})
        if not tiff_done:
            checks.append(_check("TIFF export", False, "TIFF was explicitly requested but no RGB/CMYK conversion succeeded; see export_attempts."))
    if color_space == "CMYK" and "tiff" not in requested:
        checks.append({"check": "Requested CMYK color space scope", "result": "warn", "detail": "CMYK conversion is implemented for TIFF only; SVG/PDF/PNG/EPS remain in their native RGB workflow. Request TIFF for a CMYK raster deliverable."})
    return {"pdf": pdf_done, "png": png_done, "extras": extras, "formats": sorted(requested), "checks": checks, "attempts": attempts}
