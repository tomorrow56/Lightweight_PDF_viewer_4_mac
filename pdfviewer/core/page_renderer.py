from collections import OrderedDict

import fitz
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPixmap

from pdfviewer.core.pdf_annotations import addAnnotation


def toPixmap(pix):
  imageFormat = (QImage.Format.Format_RGBA8888_Premultiplied if pix.alpha
                 else QImage.Format.Format_RGB888)
  image = QImage(pix.samples, pix.width, pix.height, pix.stride, imageFormat)
  return QPixmap.fromImage(image.copy())


class AnnotationRenderer:
  def __init__(self, document, originals):
    self.document = document
    self.originals = {a.source_xref: a for a in originals}
    self.cache = OrderedDict()
    self.cacheBytes = 0
    self.scratch = None
    self.scratchPage = None
    self.pageNumber = None

  def close(self):
    if self.scratch is not None:
      self.scratch.close()
      self.scratch = None
    self.cache.clear()
    self.cacheBytes = 0

  def temporaryPage(self, page):
    if self.pageNumber != page.number:
      if self.scratch is not None:
        self.scratch.close()
      self.scratch = fitz.open()
      self.scratchPage = self.scratch.new_page(
        width=page.mediabox.width, height=page.mediabox.height)
      self.scratchPage.set_mediabox(page.mediabox)
      self.scratchPage.set_cropbox(page.cropbox)
      self.scratchPage.set_rotation(page.rotation)
      self.pageNumber = page.number
    return self.scratchPage

  def sprite(self, page, item, scale, native=None):
    identity = ((item.id, item.modified_at) if item is not None
                else ('original', native.xref))
    key = (page.number, scale, identity)
    if key in self.cache:
      self.cache.move_to_end(key)
      return self.cache[key]
    temporary = None
    if native is None:
      original = self.originals.get(item.source_xref)
      if original == item:
        native = page.load_annot(item.source_xref)
      else:
        temporary = self.temporaryPage(page)
        native = addAnnotation(temporary, item)
    try:
      if native.flags & (fitz.PDF_ANNOT_IS_HIDDEN | fitz.PDF_ANNOT_IS_NO_VIEW):
        return None
      if native.rect.width * native.rect.height * scale * scale > 50_000_000:
        raise ValueError('注釈の描画領域が大きすぎます。倍率を下げてください。')
      pix = native.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=True)
      result = (item.id if item else f'original-{native.xref}',
                toPixmap(pix), QRectF(pix.x / scale, pix.y / scale,
                                     pix.width / scale, pix.height / scale))
    finally:
      if temporary is not None:
        temporary.delete_annot(native)
    size = result[1].width() * result[1].height() * 4
    while self.cache and self.cacheBytes + size > 64 * 1024 * 1024:
      _, removed = self.cache.popitem(last=False)
      self.cacheBytes -= removed[1].width() * removed[1].height() * 4
    if size <= 64 * 1024 * 1024:
      self.cache[key] = result
      self.cacheBytes += size
    return result

  def sprites(self, pageNumber, items, scale):
    page = self.document[pageNumber]
    result = [self.sprite(page, item, scale) for item in items]
    for native in page.annots() or []:
      if native.xref not in self.originals:
        result.append(self.sprite(page, None, scale, native))
    return [sprite for sprite in result if sprite is not None]
