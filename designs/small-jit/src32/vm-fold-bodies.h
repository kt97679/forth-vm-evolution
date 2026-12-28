LX_lit: PUSHT(OPND16(ip)); ip += 2; EXITNEXT();
LX_drop: POPT(); EXITNEXT();
LX_plus: tos += NOS; dsp += CELL_BYTES; EXITNEXT();
