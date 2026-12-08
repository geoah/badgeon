"""A stand-in for MicroPython's framebuf module, for the desktop tools.

The board draws with framebuf, a module built into MicroPython that has
no CPython counterpart, and the desktop window must show the badge's
pixels exactly. So this module imitates the few methods that src/render.py
uses, with the same results down to the bit, and tools/check_render_micropython.py
compares the two on the same frames.

Only what render.py uses is here: FrameBuffer with fill, vline and blit
in MONO_HLSB, and text in GS8. Each method follows the C code of
MicroPython's framebuf (extmod/modframebuf.c), quirks included: text
leaves unset pixels alone and silently drops pixels past the edge of the
frame, and pixel() does nothing outside the frame instead of raising.

The font is the 8x8 font MicroPython's framebuf draws text with, copied
from micropython/extmod/font_petme128_8x8.h. It is distributed under the
MIT license:

Copyright (c) 2013, 2014 Damien P. George.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
"""

MONO_HLSB = 3
GS8 = 6

# One glyph is eight bytes, one per pixel column from left to right, and
# within a byte the least significant bit is the top pixel.
FONT = (
    b"\x00\x00\x00\x00\x00\x00\x00\x00"  # 32
    b"\x00\x00\x00\x4f\x4f\x00\x00\x00"  # 33 !
    b"\x00\x07\x07\x00\x00\x07\x07\x00"  # 34 \"
    b"\x14\x7f\x7f\x14\x14\x7f\x7f\x14"  # 35 #
    b"\x00\x24\x2e\x6b\x6b\x3a\x12\x00"  # 36 $
    b"\x00\x63\x33\x18\x0c\x66\x63\x00"  # 37 %
    b"\x00\x32\x7f\x4d\x4d\x77\x72\x50"  # 38 &
    b"\x00\x00\x00\x04\x06\x03\x01\x00"  # 39 '
    b"\x00\x00\x1c\x3e\x63\x41\x00\x00"  # 40 (
    b"\x00\x00\x41\x63\x3e\x1c\x00\x00"  # 41 )
    b"\x08\x2a\x3e\x1c\x1c\x3e\x2a\x08"  # 42 *
    b"\x00\x08\x08\x3e\x3e\x08\x08\x00"  # 43 +
    b"\x00\x00\x80\xe0\x60\x00\x00\x00"  # 44 ,
    b"\x00\x08\x08\x08\x08\x08\x08\x00"  # 45 -
    b"\x00\x00\x00\x60\x60\x00\x00\x00"  # 46 .
    b"\x00\x40\x60\x30\x18\x0c\x06\x02"  # 47 /
    b"\x00\x3e\x7f\x49\x45\x7f\x3e\x00"  # 48 0
    b"\x00\x40\x44\x7f\x7f\x40\x40\x00"  # 49 1
    b"\x00\x62\x73\x51\x49\x4f\x46\x00"  # 50 2
    b"\x00\x22\x63\x49\x49\x7f\x36\x00"  # 51 3
    b"\x00\x18\x18\x14\x16\x7f\x7f\x10"  # 52 4
    b"\x00\x27\x67\x45\x45\x7d\x39\x00"  # 53 5
    b"\x00\x3e\x7f\x49\x49\x7b\x32\x00"  # 54 6
    b"\x00\x03\x03\x79\x7d\x07\x03\x00"  # 55 7
    b"\x00\x36\x7f\x49\x49\x7f\x36\x00"  # 56 8
    b"\x00\x26\x6f\x49\x49\x7f\x3e\x00"  # 57 9
    b"\x00\x00\x00\x24\x24\x00\x00\x00"  # 58 :
    b"\x00\x00\x80\xe4\x64\x00\x00\x00"  # 59 ;
    b"\x00\x08\x1c\x36\x63\x41\x41\x00"  # 60 <
    b"\x00\x14\x14\x14\x14\x14\x14\x00"  # 61 =
    b"\x00\x41\x41\x63\x36\x1c\x08\x00"  # 62 >
    b"\x00\x02\x03\x51\x59\x0f\x06\x00"  # 63 ?
    b"\x00\x3e\x7f\x41\x4d\x4f\x2e\x00"  # 64 @
    b"\x00\x7c\x7e\x0b\x0b\x7e\x7c\x00"  # 65 A
    b"\x00\x7f\x7f\x49\x49\x7f\x36\x00"  # 66 B
    b"\x00\x3e\x7f\x41\x41\x63\x22\x00"  # 67 C
    b"\x00\x7f\x7f\x41\x63\x3e\x1c\x00"  # 68 D
    b"\x00\x7f\x7f\x49\x49\x41\x41\x00"  # 69 E
    b"\x00\x7f\x7f\x09\x09\x01\x01\x00"  # 70 F
    b"\x00\x3e\x7f\x41\x49\x7b\x3a\x00"  # 71 G
    b"\x00\x7f\x7f\x08\x08\x7f\x7f\x00"  # 72 H
    b"\x00\x00\x41\x7f\x7f\x41\x00\x00"  # 73 I
    b"\x00\x20\x60\x41\x7f\x3f\x01\x00"  # 74 J
    b"\x00\x7f\x7f\x1c\x36\x63\x41\x00"  # 75 K
    b"\x00\x7f\x7f\x40\x40\x40\x40\x00"  # 76 L
    b"\x00\x7f\x7f\x06\x0c\x06\x7f\x7f"  # 77 M
    b"\x00\x7f\x7f\x0e\x1c\x7f\x7f\x00"  # 78 N
    b"\x00\x3e\x7f\x41\x41\x7f\x3e\x00"  # 79 O
    b"\x00\x7f\x7f\x09\x09\x0f\x06\x00"  # 80 P
    b"\x00\x1e\x3f\x21\x61\x7f\x5e\x00"  # 81 Q
    b"\x00\x7f\x7f\x19\x39\x6f\x46\x00"  # 82 R
    b"\x00\x26\x6f\x49\x49\x7b\x32\x00"  # 83 S
    b"\x00\x01\x01\x7f\x7f\x01\x01\x00"  # 84 T
    b"\x00\x3f\x7f\x40\x40\x7f\x3f\x00"  # 85 U
    b"\x00\x1f\x3f\x60\x60\x3f\x1f\x00"  # 86 V
    b"\x00\x7f\x7f\x30\x18\x30\x7f\x7f"  # 87 W
    b"\x00\x63\x77\x1c\x1c\x77\x63\x00"  # 88 X
    b"\x00\x07\x0f\x78\x78\x0f\x07\x00"  # 89 Y
    b"\x00\x61\x71\x59\x4d\x47\x43\x00"  # 90 Z
    b"\x00\x00\x7f\x7f\x41\x41\x00\x00"  # 91 [
    b"\x00\x02\x06\x0c\x18\x30\x60\x40"  # 92 \\
    b"\x00\x00\x41\x41\x7f\x7f\x00\x00"  # 93 ]
    b"\x00\x08\x0c\x06\x06\x0c\x08\x00"  # 94 ^
    b"\xc0\xc0\xc0\xc0\xc0\xc0\xc0\xc0"  # 95 _
    b"\x00\x00\x01\x03\x06\x04\x00\x00"  # 96 `
    b"\x00\x20\x74\x54\x54\x7c\x78\x00"  # 97 a
    b"\x00\x7f\x7f\x44\x44\x7c\x38\x00"  # 98 b
    b"\x00\x38\x7c\x44\x44\x6c\x28\x00"  # 99 c
    b"\x00\x38\x7c\x44\x44\x7f\x7f\x00"  # 100 d
    b"\x00\x38\x7c\x54\x54\x5c\x58\x00"  # 101 e
    b"\x00\x08\x7e\x7f\x09\x03\x02\x00"  # 102 f
    b"\x00\x98\xbc\xa4\xa4\xfc\x7c\x00"  # 103 g
    b"\x00\x7f\x7f\x04\x04\x7c\x78\x00"  # 104 h
    b"\x00\x00\x00\x7d\x7d\x00\x00\x00"  # 105 i
    b"\x00\x40\xc0\x80\x80\xfd\x7d\x00"  # 106 j
    b"\x00\x7f\x7f\x30\x38\x6c\x44\x00"  # 107 k
    b"\x00\x00\x41\x7f\x7f\x40\x00\x00"  # 108 l
    b"\x00\x7c\x7c\x18\x30\x18\x7c\x7c"  # 109 m
    b"\x00\x7c\x7c\x04\x04\x7c\x78\x00"  # 110 n
    b"\x00\x38\x7c\x44\x44\x7c\x38\x00"  # 111 o
    b"\x00\xfc\xfc\x24\x24\x3c\x18\x00"  # 112 p
    b"\x00\x18\x3c\x24\x24\xfc\xfc\x00"  # 113 q
    b"\x00\x7c\x7c\x04\x04\x0c\x08\x00"  # 114 r
    b"\x00\x48\x5c\x54\x54\x74\x20\x00"  # 115 s
    b"\x04\x04\x3f\x7f\x44\x64\x20\x00"  # 116 t
    b"\x00\x3c\x7c\x40\x40\x7c\x3c\x00"  # 117 u
    b"\x00\x1c\x3c\x60\x60\x3c\x1c\x00"  # 118 v
    b"\x00\x1c\x7c\x30\x18\x30\x7c\x1c"  # 119 w
    b"\x00\x44\x6c\x38\x38\x6c\x44\x00"  # 120 x
    b"\x00\x9c\xbc\xa0\xa0\xfc\x7c\x00"  # 121 y
    b"\x00\x44\x64\x74\x5c\x4c\x44\x00"  # 122 z
    b"\x00\x08\x08\x3e\x77\x41\x41\x00"  # 123 {
    b"\x00\x00\x00\xff\xff\x00\x00\x00"  # 124 |
    b"\x00\x41\x41\x77\x3e\x08\x08\x00"  # 125 }
    b"\x00\x02\x03\x01\x03\x02\x03\x01"  # 126 ~
    b"\xaa\x55\xaa\x55\xaa\x55\xaa\x55"  # 127 ?
)


class FrameBuffer:
    """A view of a bytearray in one format, with the drawing methods of MicroPython's."""

    def __init__(self, buffer, width, height, format, stride=None):
        if width < 1 or height < 1:
            raise ValueError
        self.buf = buffer
        self.width = width
        self.height = height
        if format not in (MONO_HLSB, GS8):
            raise ValueError("invalid format")
        self.format = format
        if stride is None:
            stride = width
        if stride < width:
            raise ValueError
        if format == MONO_HLSB:
            stride = (stride + 7) & ~7
        self.stride = stride
        bytes_per_row = self.stride >> 3 if format == MONO_HLSB else self.stride
        if height * bytes_per_row > len(buffer):
            raise ValueError

    def _set_pixel(self, x, y, colour):
        if self.format == MONO_HLSB:
            index = (x + y * self.stride) >> 3
            mask = 1 << (7 - (x & 7))
            if colour:
                self.buf[index] |= mask
            else:
                self.buf[index] &= ~mask
        else:
            self.buf[x + y * self.stride] = colour & 0xFF

    def _get_pixel(self, x, y):
        if self.format == MONO_HLSB:
            return self.buf[(x + y * self.stride) >> 3] >> (7 - (x & 7)) & 1
        return self.buf[x + y * self.stride]

    def _fill_rect(self, x, y, width, height, colour):
        # MicroPython clips the rectangle to the frame and does nothing
        # for one that lies entirely outside it.
        if (
            height < 1
            or width < 1
            or x + width <= 0
            or y + height <= 0
            or y >= self.height
            or x >= self.width
        ):
            return
        for row in range(max(y, 0), min(self.height, y + height)):
            for column in range(max(x, 0), min(self.width, x + width)):
                self._set_pixel(column, row, colour)

    def fill(self, colour):
        self._fill_rect(0, 0, self.width, self.height, colour)

    def fill_rect(self, x, y, width, height, colour):
        self._fill_rect(x, y, width, height, colour)

    def vline(self, x, y, height, colour):
        self._fill_rect(x, y, 1, height, colour)

    def hline(self, x, y, width, colour):
        self._fill_rect(x, y, width, 1, colour)

    def pixel(self, x, y, colour=None):
        if not (0 <= x < self.width and 0 <= y < self.height):
            return None
        if colour is None:
            return self._get_pixel(x, y)
        self._set_pixel(x, y, colour)

    def blit(self, source, x, y, key=-1):
        if (
            x >= self.width
            or y >= self.height
            or -x >= source.width
            or -y >= source.height
        ):
            return
        for row in range(max(0, -y), min(source.height, self.height - y)):
            for column in range(max(0, -x), min(source.width, self.width - x)):
                colour = source._get_pixel(column, row)
                if colour != key:
                    self._set_pixel(x + column, y + row, colour)

    def text(self, text, x, y, colour=1):
        for character in text.encode("latin-1"):
            if character < 32 or character > 127:
                character = 127
            glyph = FONT[(character - 32) * 8 : (character - 32) * 8 + 8]
            for offset, column_bits in enumerate(glyph):
                column = x + offset
                if not 0 <= column < self.width:
                    continue
                row = 0
                while column_bits:
                    if column_bits & 1 and 0 <= y + row < self.height:
                        self._set_pixel(column, y + row, colour)
                    column_bits >>= 1
                    row += 1
            x += 8
