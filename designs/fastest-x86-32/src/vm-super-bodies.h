LS_0: /* DUP >R */
 PUSHT(tos); goto LSB_0;
LSB_0:
 RPUSH(tos); POPT(); NEXT();
LS_1: /* C! R> */
 BYTE(tos) = (UNS8)NOS; tos = CELL(dsp + CELL_BYTES); dsp += 2 * CELL_BYTES; goto LSB_1;
LSB_1:
 PUSHT(RS); rp += CELL_BYTES; NEXT();
LS_2: /* AND SWAP */
 tos &= NOS; dsp += CELL_BYTES; goto LSB_2;
LSB_2:
 t = NOS; NOS = tos; tos = t; NEXT();
