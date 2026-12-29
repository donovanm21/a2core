// SPDX-License-Identifier: GPL-2.0-only
/* Standalone SM-A260F diagnostic. Never part of the boot image.
 * Read the existing driver's regmap once, without changing its selectors,
 * accessing the interrupt registers or taking ownership of the I2C address.
 */
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/regmap.h>

static const u8 words[] = { 0x08, 0x0a, 0x0c, 0x0e, 0x10, 0x1e, 0x44, 0x48, 0x4a };
static u8 regs[256];

static int show_snapshot(char *buf, const struct kernel_param *kp)
{
	int i, n = 0;

	for (i = 0; i < ARRAY_SIZE(words); i++)
		n += sysfs_emit_at(buf, n, "%02x=%2phN\n", words[i], &regs[words[i]]);
	n += sysfs_emit_at(buf, n, "92=%56phN\n", &regs[0x92]);
	n += sysfs_emit_at(buf, n, "ca=%54phN\n", &regs[0xca]);
	return n;
}

static const struct kernel_param_ops ops = { .get = show_snapshot };
module_param_cb(snapshot, &ops, NULL, 0400);

static int __init snapshot_init(void)
{
	struct device_node *np;
	struct i2c_client *client;
	struct regmap *map;
	int i, ret = -ENODEV;

	if (!of_machine_is_compatible("samsung,a2corelte"))
		return -ENODEV;
	np = of_find_node_by_path("/soc@0/i2c@13830000/fuelgauge@3b");
	if (!np)
		return -ENODEV;
	client = of_find_i2c_device_by_node(np);
	of_node_put(np);
	if (!client)
		return -ENODEV;

	device_lock(&client->dev);
	if (client->addr != 0x3b || !client->dev.driver ||
	    strcmp(client->dev.driver->name, "s2mu005-fg"))
		goto out;
	map = dev_get_regmap(&client->dev, NULL);
	if (!map)
		goto out;
	for (i = 0; i < ARRAY_SIZE(words); i++) {
		ret = regmap_raw_read(map, words[i], &regs[words[i]], 2);
		if (ret)
			goto out;
	}
	/* Samsung battery tables 3 and 4, 88 + 22 bytes. */
	for (i = 0x92; i < sizeof(regs); i += 2) {
		ret = regmap_raw_read(map, i, &regs[i], 2);
		if (ret)
			goto out;
	}
out:
	device_unlock(&client->dev);
	put_device(&client->dev);
	return ret;
}

static void __exit snapshot_exit(void) {}
module_init(snapshot_init);
module_exit(snapshot_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("A2 Core read-only fuel gauge snapshot");
