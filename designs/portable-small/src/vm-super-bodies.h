LS_0: /* C! R> */
  /* c!      */ BYTE(DS0) = (UNS8)DS1; dsp += 2 * CELL_BYTES; goto LSB_0;
LSB_0:
   /* r>      */ PUSH(RS); rp += CELL_BYTES; NEXT();
