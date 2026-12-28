"""Exchange of facilities and sealed sources with RAIS+ (IAEA, Regulatory Authority Information System).

Facilities and sources may be entered in either program:

* :mod:`.reader` reads the files that RAIS+ exports (its lists and its printed reports);
* :mod:`.compare` compares them with the register, and with what RAIS+ said the last time, so that
  a change made here is not mistaken for an old value there;
* :mod:`.writer` writes what RAIS+ does not have yet, in the form that its import page takes.

RAIS+ itself is never opened or changed by this program: files are the only connection."""
