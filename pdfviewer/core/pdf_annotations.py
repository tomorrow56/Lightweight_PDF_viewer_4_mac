from datetime import datetime
import os
import tempfile

import fitz

from pdfviewer.core.annotations import Annotation, AnnotationType


PDF_TYPES = {
  fitz.PDF_ANNOT_TEXT: AnnotationType.TEXT_NOTE.value,
  fitz.PDF_ANNOT_HIGHLIGHT: AnnotationType.HIGHLIGHT.value,
  fitz.PDF_ANNOT_UNDERLINE: AnnotationType.UNDERLINE.value,
  fitz.PDF_ANNOT_INK: AnnotationType.FREEHAND.value,
  fitz.PDF_ANNOT_SQUARE: AnnotationType.RECTANGLE.value,
  fitz.PDF_ANNOT_CIRCLE: AnnotationType.ELLIPSE.value,
  fitz.PDF_ANNOT_LINE: AnnotationType.ARROW.value,
  fitz.PDF_ANNOT_FREE_TEXT: AnnotationType.TEXT_BOX.value,
}


def readAnnotations(document):
  items = []
  for page in document:
    for native in page.annots() or []:
      if (native.type[0] not in PDF_TYPES
          or native.flags & (fitz.PDF_ANNOT_IS_READ_ONLY
                             | fitz.PDF_ANNOT_IS_LOCKED
                             | fitz.PDF_ANNOT_IS_LOCKED_CONTENTS)):
        continue
      rect = native.rect * page.rotation_matrix
      info = native.info
      color = native.colors.get('stroke') or (1, 0.84, 0)
      if len(color) == 1:
        color = color * 3
      if len(color) != 3:
        color = (1, 0.84, 0)
      item = Annotation(
        id=f'pdf-{page.number}-{native.xref}',
        source_xref=native.xref, type=PDF_TYPES[native.type[0]],
        page=page.number, x=rect.x0, y=rect.y0,
        width=rect.width, height=rect.height,
        color='#' + ''.join(f'{round(c * 255):02x}' for c in color),
        opacity=native.opacity if native.opacity >= 0 else 1,
        text=info.get('content', ''), author=info.get('title', ''),
        line_width=max(0.1, native.border.get('width', 1)),
        created_at=info.get('creationDate', ''),
        modified_at=info.get('modDate', ''),
      )
      vertices = native.vertices or []
      if item.type in ('highlight', 'underline'):
        for start in range(0, len(vertices), 4):
          quad = [fitz.Point(p) * page.rotation_matrix
                  for p in vertices[start:start + 4]]
          item.quads.append([[p.x, p.y] for p in quad])
      elif item.type == 'arrow' and len(vertices) == 2:
        item.line_ends = list(native.line_ends)
        start, end = [fitz.Point(p) * page.rotation_matrix
                      for p in vertices]
        item.x, item.y = start.x, start.y
        item.width, item.height = end.x - start.x, end.y - start.y
      elif item.type == 'freehand':
        if len(vertices) != 1:
          continue
        item.points = [dict(zip(('x', 'y'),
                           fitz.Point(p) * page.rotation_matrix))
                       for p in vertices[0]]
      items.append(item)
  return items


def pdfDate(value):
  if not value or value.startswith('D:'):
    return value
  return datetime.fromisoformat(value).strftime('D:%Y%m%d%H%M%S')


def addAnnotation(page, item):
  inverse = page.derotation_matrix
  rect = fitz.Rect(item.x, item.y,
                   item.x + item.width, item.y + item.height)
  rect.normalize()
  rect = rect * inverse
  color = tuple(int(item.color[i:i + 2], 16) / 255 for i in (1, 3, 5))
  kind = item.type
  if kind == 'text_note':
    native = page.add_text_annot(rect.tl, item.text, icon='Comment')
    popup = fitz.Rect(item.x + 30, item.y, item.x + 270, item.y + 150)
    native.set_popup(popup * inverse)
    native.set_open(True)
  elif kind in ('highlight', 'underline'):
    quads = [fitz.Quad([fitz.Point(p) * inverse for p in q])
             for q in item.quads] if item.quads else [rect.quad]
    native = (page.add_highlight_annot(quads) if kind == 'highlight'
              else page.add_underline_annot(quads))
  elif kind == 'freehand':
    points = [tuple(fitz.Point(p['x'], p['y']) * inverse) for p in item.points]
    native = page.add_ink_annot([points])
  elif kind == 'rectangle':
    native = page.add_rect_annot(rect)
  elif kind == 'ellipse':
    native = page.add_circle_annot(rect)
  elif kind == 'arrow':
    start = fitz.Point(item.x, item.y) * inverse
    end = fitz.Point(item.x + item.width, item.y + item.height) * inverse
    native = page.add_line_annot(start, end)
    native.set_line_ends(*item.line_ends)
  elif kind in ('text_box', 'stamp'):
    native = page.add_freetext_annot(
      rect, item.text, fontsize=item.font_size, fontname='japan',
      text_color=color, fill_color=(1, 1, 1), border_width=item.line_width,
      rotate=page.rotation,
    )
  else:
    raise ValueError(f'未対応の注釈です: {kind}')
  if kind not in ('text_box', 'stamp'):
    native.set_colors(stroke=color)
  if kind in ('rectangle', 'ellipse', 'arrow', 'freehand', 'text_box', 'stamp'):
    native.set_border(width=item.line_width)
  native.set_opacity(item.opacity)
  native.set_info(content=item.text, title=item.author,
                  creationDate=pdfDate(item.created_at),
                  modDate=pdfDate(item.modified_at))
  native.set_flags(native.flags | fitz.PDF_ANNOT_IS_PRINT)
  native.update()
  return native


def buildDocument(source, items, originals):
  result = fitz.open(stream=source.tobytes(), filetype='pdf')
  previous = {a.source_xref: a for a in originals if a.source_xref}
  current = {a.source_xref: a for a in items if a.source_xref}
  try:
    for xref, original in previous.items():
      if current.get(xref) != original:
        page = result[original.page]
        page.delete_annot(page.load_annot(xref))
    for item in items:
      if not item.source_xref or previous.get(item.source_xref) != item:
        addAnnotation(result[item.page], item)
    return result
  except Exception:
    result.close()
    raise


def saveDocument(source, items, originals, path):
  result = buildDocument(source, items, originals)
  directory = os.path.dirname(os.path.abspath(path))
  fd, temporary = tempfile.mkstemp(dir=directory, suffix='.pdf')
  os.close(fd)
  try:
    result.save(temporary, garbage=3, deflate=True)
    result.close()
    with fitz.open(temporary) as check:
      if check.page_count != source.page_count:
        raise ValueError('保存したPDFの検証に失敗しました。')
    with open(temporary, 'rb') as stream:
      os.fsync(stream.fileno())
    os.replace(temporary, path)
  finally:
    if not result.is_closed:
      result.close()
    if os.path.exists(temporary):
      os.unlink(temporary)
