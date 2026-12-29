"""The clocks that layouts have met so far."""

GUIDE = "https://github.com/mbaguero/gf180-fft-gen/blob/main/docs/integration.md#faster-clocks"

# In MHz, for samples and twiddle factors of up to 16 bits.
FASTEST = {16: 60, 32: 60, 64: 60, 128: 60, 256: 55, 512: 55, 1024: 50}


def fastest(config, latches="auto"):
    """Return the fastest clock in MHz that the integration guide lists for an FFT like this one."""
    bits = config.width + config.twiddle_width
    if bits > 40 or latches == "off":
        return 40
    clock = 45 if config.points == 1024 and config.natural_order else FASTEST[config.points]
    return min(clock, 50) if bits > 32 else clock


def warning(config, clock_mhz, latches="auto"):
    """Return a warning if no layout like this one has met this clock so far, or else None."""
    limit = fastest(config, latches)
    if clock_mhz > limit:
        return (
            f"{clock_mhz:g} MHz may be too fast for the layout. "
            f"FFTs like this one have only been laid out for up to {limit} MHz so far. See {GUIDE}"
        )
