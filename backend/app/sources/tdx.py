"""Lazy boundary for mootdx, whose import writes config under the user's home."""
import os


class Quotes:
    @staticmethod
    def factory(*args, **kwargs):
        if os.getenv("VERCEL"):
            raise RuntimeError("TDX desktop transport unavailable in Vercel; use HTTP providers")
        from mootdx.quotes import Quotes as Client
        return Client.factory(*args, **kwargs)
