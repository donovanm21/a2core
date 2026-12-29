// SPDX-License-Identifier: GPL-2.0-only
/*
 * Board glue for existing 6.15 SM-A260F images. Both A260FXXSEAUJ2 DTBs
 * place the interface PMIC on I2C4, not the fuel gauge bus. The Nura DT
 * has the controller, IRQ, clocks and pinmux but leaves the bus disabled.
 * Only instantiate this exact unused controller. Never scan any bus.
 */
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>

static struct platform_device *controller;
static struct i2c_client *pmic;

static int __init a2core_bus_init(void)
{
	struct i2c_board_info info = { I2C_BOARD_INFO("a2core-charger", 0x3d) };
	struct device_node *np;
	struct i2c_adapter *adapter;
	int ret = -ENODEV;

	if (!of_machine_is_compatible("samsung,a2corelte"))
		return -ENODEV;

	np = of_find_node_by_path("/soc@0/i2c@13870000");
	if (!np)
		return -ENODEV;
	if (!of_device_is_compatible(np, "samsung,exynos7870-i2c") ||
	    of_property_match_string(np, "status", "disabled") != 0 ||
	    of_get_child_count(np) || of_node_check_flag(np, OF_POPULATED))
		goto put;

	controller = of_device_alloc(np, "a2core-i2c4", NULL);
	if (!controller) {
		ret = -ENOMEM;
		goto put;
	}
	controller->name = "a2core-i2c4";
	ret = platform_device_add(controller);
	if (ret) {
		platform_device_put(controller);
		goto put;
	}

	adapter = of_get_i2c_adapter_by_node(np);
	if (!adapter) {
		ret = -ENODEV;
		goto remove;
	}
	pmic = i2c_new_client_device(adapter, &info);
	i2c_put_adapter(adapter);
	if (IS_ERR(pmic)) {
		ret = PTR_ERR(pmic);
		goto remove;
	}
	of_node_put(np);
	return 0;
remove:
	platform_device_unregister(controller);
put:
	of_node_put(np);
	return ret;
}

static void __exit a2core_bus_exit(void)
{
	i2c_unregister_device(pmic);
	platform_device_unregister(controller);
}
module_init(a2core_bus_init);
module_exit(a2core_bus_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Galaxy A2 Core legacy I2C4 board registration");
