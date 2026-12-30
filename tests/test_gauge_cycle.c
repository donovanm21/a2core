// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include "../kernel/gauge/cycle.h"

int main(void)
{
	const struct observation hold = {
		.raw = 15890, .amps = 452, .volts = 34000, .temp = 6500,
		.mode = FG_VOLT, .reset = 0, .selector = 0x10, .revision = 0x36,
		.id = 4, .ctrl = 0x10, .status0 = 0xa0, .status1 = 0xd0,
		.status2 = 0x74, .status3 = 0x4a
	};
	struct observation s;

	for (int raw = -1; raw <= 65535; ++raw) {
		int pct = raw * 100 / 16384;

		s = hold;
		s.raw = raw;
		assert((evaluate(&s, true) == RUNNING) == (pct == 96));
		s.mode = FG_CURR;
		assert((evaluate(&s, false) == RUNNING) == (pct >= 80 && pct <= 97));
		assert((evaluate(&s, false) == RESUME_SOC) == (pct == 79));
	}

#define REJECT(field, value) do { \
	s = hold; s.field = (value); assert(evaluate(&s, true) != RUNNING); \
	s.mode = FG_CURR; assert(evaluate(&s, false) != RUNNING); \
} while (0)
	REJECT(id, 3);
	REJECT(revision, 0x26);
	REJECT(ctrl, 0x12);
	/* Reproduce the 81% power guard exit with USB still present. */
	s = hold;
	s.mode = FG_CURR;
	s.raw = 13344;
	s.volts = 32175;
	s.status0 = 0x80;
	s.status2 = 0x77;
	assert(evaluate(&s, false) == POWER_ERROR);
	/* A charger fault or bad reading must not be reported as fallback. */
	s.volts = FG_FALLBACK_RAW;
	assert(evaluate(&s, false) == POWER_ERROR);
	assert(FG_FALLBACK_RAW == 33423);
	for (int v = -1; v <= 65535; v++) {
		s = hold;
		s.volts = v;
		assert((evaluate(&s, true) == RUNNING) == (v > 33423 && v <= 34406));
		s.mode = FG_CURR;
		enum exit_reason expected = (v < 31949 || v > 34406) ? OUT_OF_RANGE :
			(v <= 33423 ? VOLTAGE_FALLBACK : RUNNING);
		assert(evaluate(&s, false) == expected);
	}
	REJECT(status0, 0x80);
	REJECT(status2, 0x77);
	REJECT(status0, 0x20);
	REJECT(status1, -5);
	REJECT(status2, 0x75);
	REJECT(status3, 0);
	REJECT(amps, -5);
	REJECT(amps, 0);
	REJECT(amps, 2049);
	REJECT(amps, 65000);
	REJECT(selector, 0x26);
	REJECT(reset, 0x10);
	REJECT(volts, 31948);
	REJECT(volts, 34407);
	REJECT(temp, 2559);
	REJECT(temp, 38 * 256);
	s = hold;
	assert(evaluate(&s, false) == GAUGE_ERROR);
	s.mode = FG_CURR;
	assert(evaluate(&s, true) == GAUGE_ERROR);
	s.status1 = 0xb0;
	assert(evaluate(&s, false) == RUNNING);
	s.raw = 13000;
	s.ctrl = 0x12;
	s.amps = 65000;
	assert(evaluate(&s, false) == RESUME_SOC);
	assert(deadline(129, 100, 100) == RUNNING);
	assert(deadline(130, 100, 100) == LOST_LEASE);
	assert(deadline(FG_LIMIT + 99, 100, FG_LIMIT + 90) == RUNNING);
	assert(deadline(FG_LIMIT + 100, 100, FG_LIMIT + 90) == TIME_LIMIT);
	puts("Gauge cycle checks passed");
}
