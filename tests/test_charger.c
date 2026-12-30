// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <stdbool.h>
#include <limits.h>
#include <stdio.h>
#include "../kernel/charger/limit.h"

int main(void)
{
	/* Samples from USB top-off, pause and restore on the SM-A260F. */
	struct reading run = {4, 0x12, 0xb7, 0xd0, 0x64, 0x40, 100, 257, 4348266};
	struct reading off = {4, 0x10, 0xa0, 0xd0, 0x74, 0x4a, 99, 257, 4265625};
	struct reading r;
	int i;

	assert(decide(&run, false) == PAUSE);
	assert(decide(&off, true) == KEEP);
	off.uv = 4030000;
	for (i = -1; i <= 101; i++) {
		run.soc = off.soc = i;
		assert(decide(&run, false) == (i >= 98 && i <= 100 ? PAUSE : KEEP));
		assert(decide(&off, true) == (i >= 0 && i < 80 ? RESUME : KEEP));
		assert(decide(&off, false) == KEEP);
	}
	/* Two cycles, including both exact boundaries. */
	for (i = 0; i < 2; i++) {
		for (run.soc = 79; run.soc < 98; run.soc++)
			assert(decide(&run, false) == KEEP);
		assert(decide(&run, false) == PAUSE);
		for (off.soc = 98; off.soc >= 80; off.soc--)
			assert(decide(&off, true) == KEEP);
		assert(decide(&off, true) == RESUME);
	}
	run.soc = 98;
	off.soc = 79;
	for (i = 0; i < 256; i++) {
		r = off;
		r.ctrl = i;
		assert(decide(&r, true) == (i == 0x10 ? RESUME : KEEP));
		r = run;
		r.ctrl = i;
		assert(decide(&r, false) == (i == 0x12 ? PAUSE : KEEP));
		r = off;
		r.id = i;
		assert(decide(&r, true) == (i == 4 ? RESUME : KEEP));
		r = off;
		r.status3 = i;
		assert(decide(&r, true) == (i == 0x4a ? RESUME : KEEP));
	}
#define BLOCK(field, value) do { r = off; r.field = (value); assert(decide(&r, true) == KEEP); } while (0)
	BLOCK(temp, 49);
	BLOCK(temp, 400);
	BLOCK(temp, INT_MIN);
	BLOCK(soc, INT_MIN);
	BLOCK(uv, 2999999);
	BLOCK(uv, 4200001);
	BLOCK(uv, INT_MIN);
	/* Long USB hold on release 11. VBUS stayed present but VMID changed.
	 * Neither changed field alone should permit an automatic resume.
	 */
	r = off;
	r.uv = 3917968;
	r.status0 = 0x80;
	r.status2 = 0x77;
	assert(input_ok(&r));
	assert(decide(&r, true) == KEEP);
	BLOCK(status0, 0x80);
	BLOCK(status2, 0x77);
	BLOCK(status0, 0x20);
	BLOCK(status1, 0x50);
	BLOCK(status1, 0xa0);
	BLOCK(status2, 0x04);
	BLOCK(status3, -5);
	puts("Charger thresholds, ownership, temperature, voltage, fault and mode guards passed.");
}
