/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef A2CORE_LIMIT_H
#define A2CORE_LIMIT_H

/* Linux start threshold is exclusive. On the integer gauge, 79 resumes. */
#define STOP_SOC 98
#define START_SOC 80
/* Exact CTRL0 values. Never select buck-only, OTG or change unrelated bits. */
#define AUTO_MODE 0x12
#define HOLD_MODE 0x10

struct reading {
	int id, ctrl, status0, status1, status2, status3;
	int soc, temp, uv;
};

enum action { KEEP, PAUSE, RESUME };

static inline bool input_ok(const struct reading *r)
{
	/* VBUS_OK, DET_BAT, and Samsung's two good VBUS states. */
	return r->status0 >= 0 && (r->status0 & 0x80) &&
		(r->status1 == 0xd0 || r->status1 == 0xb0);
}

static inline enum action decide(const struct reading *r, bool our_hold)
{
	if (r->id != 4 || !input_ok(r) || r->soc < 0 || r->soc > 100 ||
	    r->status2 < 0 || r->status3 < 0)
		return KEEP;

	if (r->ctrl == AUTO_MODE && r->soc >= STOP_SOC)
		return PAUSE;

	/*
	 * Only restore a mode we actually inhibited. Require the idle state
	 * measured after that transition on this board. Do not clear faults,
	 * raise charge limits, or enable a charger found off at probe.
	 */
	if (our_hold && r->ctrl == HOLD_MODE && r->soc < START_SOC &&
	    r->status0 == 0xa0 && r->status2 == 0x74 && r->status3 == 0x4a &&
	    r->temp >= 50 && r->temp < 400 &&
	    r->uv >= 3000000 && r->uv <= 4200000)
		return RESUME;

	return KEEP;
}
#endif
