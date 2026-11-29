LS_0: /* DUP >R */
 PUSHT(tos); goto LSB_0;
LSB_0:
 RPUSH(tos); POPT(); NEXT();
LS_1: /* >R C! */
 RPUSH(tos); POPT(); goto LSB_1;
LSB_1:
 BYTE(tos) = (UNS8)NOS; tos = CELL(dsp + CELL_BYTES); dsp += 2 * CELL_BYTES; NEXT();
LS_2: /* ROT DUP */
 t = CELL(dsp + CELL_BYTES); CELL(dsp + CELL_BYTES) = NOS; NOS = tos; tos = t; goto LSB_2;
LSB_2:
 PUSHT(tos); NEXT();
LS_3: /* R@ ROT */
 PUSHT(RS); goto LSB_3;
LSB_3:
 t = CELL(dsp + CELL_BYTES); CELL(dsp + CELL_BYTES) = NOS; NOS = tos; tos = t; NEXT();
