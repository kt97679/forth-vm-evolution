LX_lit: PUSHT(OPND16(ip)); ip += 2; EXITNEXT();
LX_drop: POPT(); EXITNEXT();
LX_fetch: tos = CELL(tos); EXITNEXT();
LX_store: CELL(tos) = NOS; tos = CELL(dsp + CELL_BYTES); dsp += 2 * CELL_BYTES; EXITNEXT();
