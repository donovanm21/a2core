// SPDX-License-Identifier: GPL-2.0-only
/*
 * SM-A260F only. Samsung's bootloader leaves DECON and DSIM scanning out
 * a simple framebuffer. Use only its command FIFO, never change the link,
 * clocks, PHY, reset or power rails. Retire this with native Exynos7870 DRM.
 *
 * Register layout and short write protocol: Samsung decon_7870/regs-dsim.h,
 * dsim_drv.c and panels/td4101_a2corelte_lcd_ctrl.c. This DSIM revision
 * uses FIFOCTRL bit 10 (not the older Exynos bit 22) for header empty.
 */
#include <linux/backlight.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>
#include <video/mipi_display.h>

#define DRIVER "a2core_backlight"
#define DSIM_BASE 0x14800000
#define DSIM_SIZE 0x100
#define LINK_STATUS 0x04
#define PLL_STABLE BIT(24)
#define CLKCTRL 0x10
#define HS_BYTE_ESC (BIT(20) | BIT(17) | BIT(16))
#define RESOL 0x20
#define CONFIG_REG 0x30
#define VIDEO_MODE BIT(18)
#define VC_LANES (GENMASK(17, 16) | GENMASK(6, 0))
#define TWO_LANES (BIT(5) | GENMASK(2, 0))
#define INTSRC 0x34
#define HEADER_SENT BIT(28)
#define PKTHDR 0x3c
#define SFR_CTRL 0x48
#define STANDBY BIT(4)
#define FIFOCTRL 0x4c
#define HEADER_EMPTY BIT(10)
#define HEADER_FULL BIT(11)
#define DEFAULT_LEVEL 76 /* Samsung's default user level 128 maps to 76 */

static void __iomem *dsim;
static struct backlight_device *bl;
static int last_level = -ENODATA;

static bool running(void)
{
	u32 cfg = readl(dsim + CONFIG_REG);

	return (cfg & (VIDEO_MODE | VC_LANES)) == (VIDEO_MODE | TWO_LANES) &&
		readl(dsim + RESOL) == ((960 << 16) | 540) &&
		(readl(dsim + LINK_STATUS) & PLL_STABLE) &&
		(readl(dsim + CLKCTRL) & HS_BYTE_ESC) == HS_BYTE_ESC &&
		(readl(dsim + SFR_CTRL) & STANDBY);
}

/* Only called under the backlight core's update_lock or after unregister. */
static int send_level(u8 level)
{
	u32 value;
	int ret;

	if (!running())
		return -ENODEV;

	ret = readl_poll_timeout(dsim + FIFOCTRL, value,
		(value & (HEADER_EMPTY | HEADER_FULL)) == HEADER_EMPTY, 100, 50000);
	if (ret)
		return ret;

	/* Acknowledge only the command completion flag (write-one-to-clear). */
	writel(HEADER_SENT, dsim + INTSRC);
	if (readl(dsim + INTSRC) & HEADER_SENT)
		return -EIO;
	writel(MIPI_DSI_DCS_SHORT_WRITE_PARAM |
	       (MIPI_DCS_SET_DISPLAY_BRIGHTNESS << 8) | (level << 16),
	       dsim + PKTHDR);
	ret = readl_poll_timeout(dsim + INTSRC, value, value & HEADER_SENT,
				 100, 50000);
	if (ret)
		return ret;
	writel(HEADER_SENT, dsim + INTSRC);
	WRITE_ONCE(last_level, level);
	return 0;
}

static int update(struct backlight_device *bd)
{
	return send_level(backlight_get_brightness(bd));
}

static int get_level(struct backlight_device *bd)
{
	/* Last completed transfer, not an optical measurement. */
	return READ_ONCE(last_level);
}

static const struct backlight_ops ops = {
	.update_status = update,
	.get_brightness = get_level,
};

static int __init a2core_init(void)
{
	struct backlight_properties props = {
		.type = BACKLIGHT_RAW,
		.max_brightness = 255,
		.brightness = DEFAULT_LEVEL,
	};
	struct device_node *node;
	bool simple;
	int ret;

	if (!of_machine_is_compatible("samsung,a2corelte"))
		return -ENODEV;
	node = of_find_node_by_path("/chosen/framebuffer@67000000");
	if (!node)
		return -ENODEV;
	simple = of_device_is_compatible(node, "simple-framebuffer") &&
		 of_device_is_available(node);
	of_node_put(node);
	if (!simple)
		return -ENODEV;
	node = of_find_compatible_node(NULL, NULL, "samsung,exynos7870-mipi-dsi");
	if (node) {
		of_node_put(node);
		return -EBUSY;
	}
	if (!request_mem_region(DSIM_BASE, DSIM_SIZE, DRIVER))
		return -EBUSY;
	dsim = ioremap(DSIM_BASE, DSIM_SIZE);
	if (!dsim) {
		ret = -ENOMEM;
		goto release;
	}
	if (!running()) {
		ret = -ENODEV;
		goto unmap;
	}
	/* Loading the module does not change the bootloader brightness. */
	bl = backlight_device_register("a2core", NULL, NULL, &ops, &props);
	if (!IS_ERR(bl))
		return 0;
	ret = PTR_ERR(bl);
unmap:
	iounmap(dsim);
release:
	release_mem_region(DSIM_BASE, DSIM_SIZE);
	return ret;
}

static void __exit a2core_exit(void)
{
	backlight_device_unregister(bl);
	if (last_level >= 0 && last_level != DEFAULT_LEVEL && send_level(DEFAULT_LEVEL))
		pr_warn(DRIVER ": failed to restore normal brightness\n");
	iounmap(dsim);
	release_mem_region(DSIM_BASE, DSIM_SIZE);
}

module_init(a2core_init);
module_exit(a2core_exit);
MODULE_DESCRIPTION("Galaxy A2 Core TD4101 backlight for bootloader simplefb");
MODULE_LICENSE("GPL");
