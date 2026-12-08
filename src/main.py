"""The file the board runs when it starts: it hands over to the game's front end."""

import machine

# Driven high before anything else, before even an import, as on battery the
# board turns off unless this pin is high soon after it starts, and the
# press that starts it may be a short one. badger drives it high again on
# its own.
machine.Pin(10, machine.Pin.OUT, value=1)

import badger  # noqa: E402

badger.main()
