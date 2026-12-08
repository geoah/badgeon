"""The file the board runs when it starts: it hands over to the game's front end."""

import machine

# Driven high before anything else, before even an import, as on battery the
# board turns off unless this pin is high soon after it starts, and the
# press that starts it may be a short one. badger drives it high again on
# its own.
machine.Pin(10, machine.Pin.OUT, value=1)

# The greyscale buffer of the display, 128 by 296 pixels with one byte
# each, is made before the front end is imported. It is the largest block
# the board ever asks for, and the compiling of the modules of the front
# end leaves the heap too broken up to hold it, although most of the heap
# is free: made after the imports, it has been seen to fail in a heap of
# the board's size.
portrait = bytearray(128 * 296)

import badger  # noqa: E402

badger.main(portrait)
