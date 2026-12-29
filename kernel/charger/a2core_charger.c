// SPDX-License-Identifier: GPL-2.0-only
/*
 * Limited S2MU005 EVT4 charge control on SM-A260F.
 * Samsung A260FXXSEAUJ2 sets CONFIG_S2MU005_EVT4_DISABLE_BUCK_MODE.
 * Use Samsung's all-off/charger transitions. Preserve firmware programming
 * of float voltage, current, timers, protection and USB detection.
 */
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/power_supply.h>
#include <linux/workqueue.h>
#include "limit.h"

#define REV_ID 0x73
#define STATUS0 0x08
#define CTRL0 0x0e
#define POLL_MS 5000

struct charger {
	struct i2c_client *client;
	struct power_supply *fg, *supply;
	struct delayed_work poll;
	bool held;
	int online, status, behaviour;
};

static int gauge(struct power_supply *fg, enum power_supply_property p)
{
	union power_supply_propval v;

	return power_supply_get_property(fg, p, &v) ? INT_MIN : v.intval;
}

static int read_sample(struct charger *c, struct reading *r)
{
	struct i2c_client *i2c = c->client;

	r->id = i2c_smbus_read_byte_data(i2c, REV_ID);
	if (r->id != 4)
		return -ENODEV;
	r->soc = gauge(c->fg, POWER_SUPPLY_PROP_CAPACITY);
	r->temp = gauge(c->fg, POWER_SUPPLY_PROP_TEMP);
	r->uv = gauge(c->fg, POWER_SUPPLY_PROP_VOLTAGE_NOW);
	r->status0 = i2c_smbus_read_byte_data(i2c, STATUS0);
	r->status1 = i2c_smbus_read_byte_data(i2c, STATUS0 + 1);
	r->status2 = i2c_smbus_read_byte_data(i2c, STATUS0 + 2);
	r->status3 = i2c_smbus_read_byte_data(i2c, STATUS0 + 3);
	r->ctrl = i2c_smbus_read_byte_data(i2c, CTRL0);
	if (r->ctrl < 0 || r->status0 < 0 || r->status1 < 0 ||
	    r->status2 < 0 || r->status3 < 0 || r->soc < 0 || r->soc > 100)
		return -EIO;
	return 0;
}

static int transition(struct charger *c, struct reading *r, enum action a)
{
	struct i2c_client *i2c = c->client;
	int next = a == PAUSE ? HOLD_MODE : AUTO_MODE;
	int ret;

	/* Reject a changed source or mode immediately before the only write. */
	if (i2c_smbus_read_byte_data(i2c, STATUS0 + 1) != r->status1 ||
	    i2c_smbus_read_byte_data(i2c, STATUS0) != r->status0 ||
	    i2c_smbus_read_byte_data(i2c, STATUS0 + 3) != r->status3 ||
	    i2c_smbus_read_byte_data(i2c, CTRL0) != r->ctrl)
		return -EAGAIN;
	ret = i2c_smbus_write_byte_data(i2c, CTRL0, next);
	if (ret < 0)
		return ret;
	c->held = a == PAUSE;
	ret = i2c_smbus_read_byte_data(i2c, CTRL0);
	if (ret != next)
		return -EIO;
	dev_info(&i2c->dev, "charging %s at %d%% (%d uV, %d deci-C)\n",
		 c->held ? "paused" : "restored", r->soc, r->uv, r->temp);
	r->ctrl = next;
	return 0;
}

static void poll_charger(struct work_struct *work)
{
	struct charger *c = container_of(to_delayed_work(work), struct charger, poll);
	int online = -1, status = POWER_SUPPLY_STATUS_UNKNOWN, behaviour = -1;
	struct reading r;
	enum action a;
	int ret;

	ret = read_sample(c, &r);
	if (ret)
		goto report;
	if (r.ctrl != HOLD_MODE)
		c->held = false;
	a = decide(&r, c->held);
	if (a != KEEP) {
		ret = transition(c, &r, a);
		if (ret)
			goto report;
	}
	online = !!(r.status0 & BIT(7));
	if (r.ctrl == HOLD_MODE && c->held) {
		behaviour = POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE;
		status = POWER_SUPPLY_STATUS_NOT_CHARGING;
		if (input_ok(&r) && r.soc < START_SOC)
			dev_warn_ratelimited(&c->client->dev,
				"resume blocked at %d%%, temp %d, uV %d, status %02x %02x %02x %02x\n",
				r.soc, r.temp, r.uv, r.status0, r.status1, r.status2, r.status3);
	} else if (r.ctrl == AUTO_MODE) {
		behaviour = POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO;
		status = online && (r.status0 & BIT(4)) ? POWER_SUPPLY_STATUS_CHARGING :
			 POWER_SUPPLY_STATUS_NOT_CHARGING;
	}
report:
	if (ret)
		dev_err_ratelimited(&c->client->dev, "charge limit check failed: %d\n", ret);
	if (online != c->online || status != c->status || behaviour != c->behaviour) {
		WRITE_ONCE(c->online, online);
		WRITE_ONCE(c->status, status);
		WRITE_ONCE(c->behaviour, behaviour);
		power_supply_changed(c->supply);
	}
	queue_delayed_work(system_freezable_wq, &c->poll, msecs_to_jiffies(POLL_MS));
}

static enum power_supply_property properties[] = {
	POWER_SUPPLY_PROP_ONLINE,
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD,
};

static int get_property(struct power_supply *psy, enum power_supply_property p,
			union power_supply_propval *v)
{
	struct charger *c = power_supply_get_drvdata(psy);

	switch (p) {
	case POWER_SUPPLY_PROP_ONLINE:
		v->intval = READ_ONCE(c->online);
		break;
	case POWER_SUPPLY_PROP_STATUS:
		v->intval = READ_ONCE(c->status);
		break;
	case POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR:
		v->intval = READ_ONCE(c->behaviour);
		break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD:
		v->intval = START_SOC;
		break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD:
		v->intval = STOP_SOC;
		break;
	default:
		return -EINVAL;
	}
	return v->intval < 0 ? -ENODATA : 0;
}

static const struct power_supply_desc desc = {
	.name = "a2core-charger",
	.type = POWER_SUPPLY_TYPE_USB,
	.properties = properties,
	.num_properties = ARRAY_SIZE(properties),
	.charge_behaviours = BIT(POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO) |
			     BIT(POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE),
	.get_property = get_property,
};

static int charger_probe(struct i2c_client *client)
{
	struct power_supply_config cfg = {};
	struct device_node *np;
	struct charger *c;
	bool match;

	np = of_find_node_by_path("/soc@0/i2c@13870000");
	match = np && client->adapter->dev.of_node == np;
	of_node_put(np);
	if (!match || client->addr != 0x3d ||
	    !of_machine_is_compatible("samsung,a2corelte"))
		return -ENODEV;
	if (i2c_smbus_read_byte_data(client, REV_ID) != 4)
		return dev_err_probe(&client->dev, -ENODEV, "unverified PMIC revision\n");

	c = devm_kzalloc(&client->dev, sizeof(*c), GFP_KERNEL);
	if (!c)
		return -ENOMEM;
	c->client = client;
	c->online = c->behaviour = -1;
	c->fg = power_supply_get_by_name("s2mu005-fg");
	if (!c->fg)
		return -EPROBE_DEFER;
	i2c_set_clientdata(client, c);
	cfg.drv_data = c;
	c->supply = devm_power_supply_register(&client->dev, &desc, &cfg);
	if (IS_ERR(c->supply)) {
		power_supply_put(c->fg);
		return PTR_ERR(c->supply);
	}
	INIT_DELAYED_WORK(&c->poll, poll_charger);
	queue_delayed_work(system_freezable_wq, &c->poll, 0);
	return 0;
}

static void charger_shutdown(struct i2c_client *client)
{
	struct charger *c = i2c_get_clientdata(client);

	cancel_delayed_work_sync(&c->poll);
	/* Never force a restart during thermal shutdown or on driver removal. */
	if (c->held)
		dev_info(&client->dev, "leaving charging paused\n");
}

static void charger_remove(struct i2c_client *client)
{
	struct charger *c = i2c_get_clientdata(client);

	charger_shutdown(client);
	power_supply_put(c->fg);
}

static const struct i2c_device_id charger_id[] = {
	{ "a2core-charger" }, {}
};
MODULE_DEVICE_TABLE(i2c, charger_id);
static struct i2c_driver charger_driver = {
	.driver.name = "a2core-charger",
	.probe = charger_probe,
	.remove = charger_remove,
	.shutdown = charger_shutdown,
	.id_table = charger_id,
};
module_i2c_driver(charger_driver);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Galaxy A2 Core S2MU005 EVT4 charge limiter");
