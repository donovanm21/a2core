// SPDX-License-Identifier: GPL-2.0-only
/* One supervised USB hold. Never write the charger or gauge calibration. */
#include <linux/crc32.h>
#include <linux/delay.h>
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/reboot.h>
#include <linux/workqueue.h>
#include "cycle.h"

static struct i2c_client *fg, *usb;
static struct delayed_work guard;
static DEFINE_MUTEX(lock);
static time64_t start, pulse;
static bool ready, attempted, owned;
static enum exit_reason reason;
static int initial;

static int byte_at(struct i2c_client *c, u8 reg)
{
	return i2c_smbus_read_byte_data(c, reg);
}

static int word_at(u8 reg)
{
	u8 data[2];

	if (i2c_smbus_read_i2c_block_data(fg, reg, 2, data) != 2)
		return -EIO;
	return data[0] | (data[1] << 8);
}

/* Match all 110 bytes of the previously verified age-0 snapshot, including
 * the four read-only cells. Treat a different snapshot as unsupported.
 */
static bool matches(void)
{
	u8 table[110];
	unsigned int i;
	int v;

	if (byte_at(fg, 0x48) != 0x36 || byte_at(fg, 0x4b) != 0x0b ||
	    word_at(0x0e) != 0x28a0 || word_at(0x10) != 0x0a28 ||
	    (word_at(0x44) & 0xfff) != 0x800 || byte_at(fg, 0x1f) != 0 ||
	    byte_at(fg, 0x0c) != 0x10 || byte_at(fg, FG_MODE) != FG_VOLT ||
	    byte_at(usb, 0x73) != 4)
		return false;
	for (i = 0; i < sizeof(table); i += 2) {
		v = word_at(0x92 + i);
		if (v < 0)
			return false;
		table[i] = v;
		table[i + 1] = v >> 8;
	}
	return (crc32_le(~0U, table, sizeof(table)) ^ ~0U) == 0xe0c8ea54;
}

static enum exit_reason inspect(bool starting)
{
	struct observation s = {
		.raw = word_at(8), .amps = word_at(6), .volts = word_at(4),
		.temp = word_at(10), .selector = byte_at(fg, 0x0c),
		.reset = byte_at(fg, 0x1f), .revision = byte_at(fg, 0x48),
		.id = byte_at(usb, 0x73), .status0 = byte_at(usb, 0x08),
		.status1 = byte_at(usb, 0x09), .status2 = byte_at(usb, 0x0a),
		.status3 = byte_at(usb, 0x0b), .ctrl = byte_at(usb, 0x0e),
		.mode = byte_at(fg, FG_MODE),
	};
	enum exit_reason why = evaluate(&s, starting);

	if (starting)
		initial = s.raw;
	else if (why)
		pr_info("fg-cycle: exit %d raw_soc=%d raw_vbat=%d status=%02x %02x %02x %02x\n",
			why, s.raw, s.volts, s.status0, s.status1, s.status2, s.status3);
	return why;
}

/* Pin the module before the first write. Even an ambiguous write must be
 * followed by verified restoration before normal unload is possible.
 */
static void restore(enum exit_reason why)
{
	int i;

	if (!owned)
		return;
	if (!reason)
		reason = why;
	for (i = 0; i < 3; i++) {
		if (byte_at(fg, FG_MODE) != FG_VOLT) {
			i2c_smbus_write_byte_data(fg, FG_MODE, FG_VOLT);
			msleep(20);
		}
		if (byte_at(fg, FG_MODE) == FG_VOLT) {
			pr_info("fg-cycle: voltage mode verified, reason %d\n", reason);
			owned = false;
			module_put(THIS_MODULE);
			return;
		}
	}
	pr_err_ratelimited("fg-cycle: voltage mode restoration unconfirmed\n");
}

static void check(struct work_struct *work)
{
	enum exit_reason why;

	mutex_lock(&lock);
	if (owned) {
		why = reason ?: deadline(ktime_get_boottime_seconds(), start, pulse);
		why = why ?: inspect(false);
		if (why)
			restore(why);
		if (owned)
			schedule_delayed_work(&guard, HZ);
	}
	mutex_unlock(&lock);
}

static int control(const char *val, const struct kernel_param *kp)
{
	int rc = 0;
	enum exit_reason why;

	mutex_lock(&lock);
	if (!ready) {
		rc = -ENODEV;
	} else if (sysfs_streq(val, "stop")) {
		attempted = true;
		restore(STOPPED);
	} else if (sysfs_streq(val, "tick") && owned && !reason) {
		time64_t now = ktime_get_boottime_seconds();

		why = deadline(now, start, pulse);
		if (why)
			restore(why);
		else
			pulse = now;
	} else if (sysfs_streq(val, "start") && !attempted) {
		attempted = true;
		if (!matches() || inspect(true) || !try_module_get(THIS_MODULE)) {
			rc = -EAGAIN;
			goto out;
		}
		start = pulse = ktime_get_boottime_seconds();
		owned = true;
		if (i2c_smbus_write_byte_data(fg, FG_MODE, FG_CURR) ||
		    byte_at(fg, FG_MODE) != FG_CURR) {
			restore(WRITE_ERROR);
			rc = -EIO;
		} else {
			pr_info("fg-cycle: current mode verified\n");
		}
		if (owned)
			schedule_delayed_work(&guard, HZ);
	} else {
		rc = -EINVAL;
	}
out:
	mutex_unlock(&lock);
	return rc;
}

static int sample(char *buf, const struct kernel_param *kp)
{
	int n = -ENODEV;

	mutex_lock(&lock);
	if (ready)
		n = sysfs_emit(buf, "%d %d %d %d %d\n", byte_at(fg, FG_MODE),
			       word_at(8), owned, reason, initial);
	mutex_unlock(&lock);
	return n;
}

static const struct kernel_param_ops read_ops = { .get = sample };
static const struct kernel_param_ops write_ops = { .set = control };
module_param_cb(sample, &read_ops, NULL, 0400);
module_param_cb(control, &write_ops, NULL, 0200);

static int reboot(struct notifier_block *nb, unsigned long action, void *ptr)
{
	mutex_lock(&lock);
	attempted = true;
	restore(STOPPED);
	mutex_unlock(&lock);
	return NOTIFY_DONE;
}

static struct notifier_block nb = { .notifier_call = reboot };

static struct i2c_client *find_client(const char *id, const char *name,
				      const char *path, int addr)
{
	struct device *dev = bus_find_device_by_name(&i2c_bus_type, NULL, id);
	struct i2c_client *c;
	struct device_node *node;
	bool good;

	if (!dev)
		return NULL;
	device_lock(dev);
	node = of_find_node_by_path(path);
	c = i2c_verify_client(dev);
	good = node && c && c->addr == addr && dev->driver &&
		!strcmp(dev->driver->name, name) && c->adapter->dev.of_node == node;
	of_node_put(node);
	device_unlock(dev);
	if (!good) {
		put_device(dev);
		return NULL;
	}
	return c;
}

static void release_clients(void)
{
	mutex_lock(&lock);
	if (usb)
		put_device(&usb->dev);
	if (fg)
		put_device(&fg->dev);
	fg = usb = NULL;
	mutex_unlock(&lock);
}

static int __init cycle_init(void)
{
	int rc = -ENODEV;

	if (!of_machine_is_compatible("samsung,a2corelte"))
		return rc;
	INIT_DELAYED_WORK(&guard, check);
	fg = find_client("1-003b", "s2mu005-fg", "/soc@0/i2c@13830000", 0x3b);
	usb = find_client("4-003d", "a2core-charger", "/soc@0/i2c@13870000", 0x3d);
	if (!fg || !usb || !matches())
		goto fail;
	rc = register_reboot_notifier(&nb);
	if (rc)
		goto fail;
	mutex_lock(&lock);
	ready = true;
	mutex_unlock(&lock);
	return 0;
fail:
	release_clients();
	return rc;
}

static void __exit cycle_exit(void)
{
	mutex_lock(&lock);
	ready = false;
	mutex_unlock(&lock);
	unregister_reboot_notifier(&nb);
	cancel_delayed_work_sync(&guard);
	release_clients();
}
module_init(cycle_init);
module_exit(cycle_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Supervised A2 Core USB discharge gauge cycle");
