/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef A2CORE_FG_CYCLE_H
#define A2CORE_FG_CYCLE_H

/* For one supervised hold on the verified EVT4 charger and rev 3 gauge. */
#define FG_MODE 0x4a
#define FG_VOLT 0xff
#define FG_CURR 0x10
#define FG_LEASE 30
#define FG_LIMIT 3600
/* RVBAT has 8192 counts per volt. Round down to the last eligible count. */
#define FG_FALLBACK_RAW (4080 * 8192 / 1000)

enum exit_reason {
	RUNNING, RESUME_SOC, TIME_LIMIT, LOST_LEASE, STOPPED, WRITE_ERROR,
	GAUGE_ERROR, POWER_ERROR, OUT_OF_RANGE, VOLTAGE_FALLBACK
};

struct observation {
	int raw, amps, volts, temp, mode, reset, selector, revision;
	int id, ctrl, status0, status1, status2, status3;
};

/* Register units. Negative SMBus errors and unsigned two's complement
 * charging currents must both fail closed. Use the same SOC floor as Linux.
 */
static inline enum exit_reason evaluate(const struct observation *s, bool start)
{
	int soc;

	if (s->mode != (start ? FG_VOLT : FG_CURR) || s->selector != 0x10 ||
	    s->reset != 0 || s->revision != 0x36 || s->raw < 0 || s->raw > 16384)
		return GAUGE_ERROR;
	soc = s->raw * 100 / 16384;
	/* The charger may already have resumed during the 79% poll. */
	if (!start && soc == 79)
		return RESUME_SOC;
	if ((start ? soc != 96 : (soc < 80 || soc > 97)) ||
	    s->amps <= 0 || s->amps > 2048 || s->temp < 10 * 256 ||
	    s->temp >= 38 * 256 || s->volts < 31949 || s->volts > 34406)
		return OUT_OF_RANGE;
	if (s->id != 4 || s->ctrl != 0x10 || s->status0 != 0xa0 ||
	    (s->status1 != 0xb0 && s->status1 != 0xd0) ||
	    s->status2 != 0x74 || s->status3 != 0x4a)
		return POWER_ERROR;
	/* Never enter below the floor. A single dip ends this one-shot run.
	 * Reject faults above before classifying a planned return.
	 */
	if (s->volts <= FG_FALLBACK_RAW)
		return start ? OUT_OF_RANGE : VOLTAGE_FALLBACK;
	return RUNNING;
}

static inline enum exit_reason deadline(long long now, long long start,
				       long long pulse)
{
	if (now >= start + FG_LIMIT)
		return TIME_LIMIT;
	if (now >= pulse + FG_LEASE)
		return LOST_LEASE;
	return RUNNING;
}
#endif
