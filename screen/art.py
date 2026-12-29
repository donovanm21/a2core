"""Build-time wallpaper, icons and a small bitmap font for the 540x960 panel."""
import math
import random
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, S = 540, 960, 4
font_path = '/usr/share/fonts/truetype/ubuntu/UbuntuSans[wdth,wght].ttf'
rng = random.Random(7870)
night = '#0a1322'
mint = '#64e4cf'
label = '#b1bed2'


def color(h):
    return bytes.fromhex(h[1:])


def mix(a, b, t):
    return tuple(round(x + (y-x)*t) for x, y in zip(a, b))


def points(*xy):
    return [round(i*S) for i in xy]


def disc(x, y, r, c):
    d.ellipse(points(x-r, y-r, x+r, y+r), fill=c)


def line(coords, c=mint, width=2.35):
    d.line(points(*coords), fill=c, width=round(S*width), joint='curve')
    for i in (0, len(coords)-2):
        disc(coords[i], coords[i+1], width/2, c)


def rect(coords, r, c=mint, width=2):
    d.rounded_rectangle(points(*coords), radius=r*S, outline=c, width=round(width*S))


def font(size, weight):
    f = ImageFont.truetype(font_path, size*S)
    f.set_variation_by_axes([100, weight])
    return f


def text(x, y, string, size=21, weight=500, fill=label):
    d.text(points(x, y), string, font=font(size, weight), fill=fill, anchor='lm')


def pine(x, y, h, c):
    width = h*rng.uniform(.11, .185)
    line((x, y-h, x, y), c, max(.55, width*.12))
    for sign in [-1, 1]:
        for i in range(2, 18):
            a = i/20
            v = y-h*(1-a)
            w = width*a*rng.uniform(.66, 1.14)
            d.polygon(points(x, v-h*.16, x+sign*w, v, x+sign*w*.55, v-.02*h,
                             x+sign*w*.75, v+h*.03, x, v), c)


def mountains(anchors, jitter, c, trees=0):
    ridge = []
    def segment(x, y, u, v, scale):
        if u-x <= 1:
            ridge.append((x, y))
            return
        m = (u+x)/2
        n = (v+y)/2 + rng.uniform(-scale, scale)
        segment(x, y, m, n, scale*.61)
        segment(m, n, u, v, scale*.61)
    for a, b in zip(anchors, anchors[1:]):
        segment(*a, *b, jitter)
    d.polygon([(round(x*S), round(y*S)) for x, y in ridge + [anchors[-1],
               (W, 415), (0, 415)]], fill=c)
    if trees:
        for x, y in ridge[::3]:
            h = (abs(x-268)/270)**2 * trees
            if h > 1:
                pine(x, y+2, rng.uniform(.13*h, h), c)


# A twilight inlet. Lines and trees are rasterized once, never on the phone.
art = Image.new('RGB', (W*S, H*S), night)
d = ImageDraw.Draw(art)
stops = [(0, '#101b34'), (90, '#192c59'), (183, '#41548b'), (234, '#8a77a5'),
         (272, '#de8e9a'), (308, '#ffba8f'), (342, '#ffdc9e')]
for (a, c), (b, e) in zip(stops, stops[1:]):
    for y in range(a*S, b*S):
        d.line((0, y, W*S, y), mix(color(c), color(e), (y/S-a)/(b-a)))
for _ in range(113):
    x, y = rng.random()*W, rng.uniform(4, 228)
    if 94 < x < 446 and 68 < y < 221:
        continue
    disc(x, y, rng.uniform(.35, 1.35),
         mix(art.getpixel((int(x*S), int(y*S))), (248, 251, 255), rng.uniform(.22, .89)))
for x, y in [(55, 146), (426, 80), (480, 206), (173, 31)]:
    for a, b in [(1, 4), (4, 1)]:
        d.polygon(points(x-a,y,x,y-b,x+a,y,x,y+b), '#c9d8ef')
for r in range(100, 34, -1):
    # Warm haze feathered into the sky around the disc.
    if r == 100:
        glow = Image.new('L', (200*S, 200*S))
        gd = ImageDraw.Draw(glow)
    gd.ellipse(points(100-r,100-r,100+r,100+r), fill=int(95*((100-r)/65)**1.8))
art.paste('#ffad79', tuple(points(282,178,482,378)), glow)
disc(382, 278, 35, '#ffedbd')
for x,y,w in [(438,251,97), (361,284,70), (7,237,64), (94,263,115), (156,267,90), (464,254,64)]:
    d.polygon(points(x,y, x+w*.45,y-1.3, x+w,y, x+w*.6,y+1), '#ffa795')
mountains([(0,263),(44,282),(122,258),(181,284),(213,271),(302,308),(366,291),
           (405,297),(478,268),(540,250)],6,'#996985')
mountains([(0,245),(78,279),(121,294),(177,275),(262,311),(320,319),
           (391,300),(459,277),(501,283),(540,265)],5,'#685882')
mountains([(0,247),(35,257),(112,303),(140,298),(216,315),(258,324),
           (354,331),(452,301),(540,274)],5,'#414572',11)
mountains([(0,273),(94,303),(182,328),(255,332),(287,342),(370,339),
           (455,322),(540,282)],3,'#253658',20)
for y in range(336,416):
    c=mix(color('#937494'),color('#101d36'),min(1,(y-336)/64))
    d.rectangle(points(0,y,540,y+1),c)
    for _ in range(16):
        x=rng.random()*W
        w=rng.uniform(2,51)
        d.line(points(x,y,x+w,y),mix(c,color('#ffe4bd' if abs(x-365)<44 else '#fed0c9'),
                                    rng.random()*.35*(416-y)/80),width=rng.randint(1,4))
mountains([(0,284),(43,308),(116,334),(184,343),(269,349),(273,350),
           (389,351),(469,325),(540,315)],2,'#142645',23)
# Leave the sunlit middle channel open.
# The closer ridgeline is reflected across its shoreline.
for y in range(353,416):
    c=mix(color('#68648d'),color(night),min(1,(y-353)/54))
    d.rectangle(points(0,y,W,y+1),c)
    for _ in range(22):
        x=rng.random()*W
        d.line(points(x,y,x+rng.uniform(3,47),y),
               mix(c,color('#ffc8b9' if 296<x<406 else '#c7b7e0'),
                   rng.random()*.35*(416-y)/63),width=rng.randint(1,4))
for i in range(33):
    x,y=rng.gauss(363,12),rng.uniform(353,387)
    d.line(points(x-8,y,x+rng.uniform(4,22),y),mix(color('#ffc49b'),color('#414066'),(y-353)/34),width=3)
mountains([(0,322),(75,344),(150,357),(198,362),(236,368),(283,372),(311,378),
           (313,380),(378,382),(452,358),(540,335)],1.4,'#101e35',49)
mountains([(0,342),(96,364),(144,378),(239,392),(289,396),(322,398),(398,391),
           (462,374),(540,353)],1.1,night,53)
for a in [(15,351,102),(42,361,70),(74,370,50),(111,383,40),(518,366,85),(489,377,68),(469,380,49),(441,389,33)]:
    pine(*a, night)

# Masthead and metric labels.
for y in [33,48]:
    rect((34,y,66,y+12), 3, '#f0f5ff', 2.4)
    disc(41,y+6,1.7,mint)
for y in [536,671,820]:
    line((34,y,506,y),'#273448',1)
for x, y, title in [(34,449,'Wi-Fi'),(280,449,'IP address'),(34,578,'Battery'),
                     (280,578,'Battery temp'),(34,713,'Memory'),(280,713,'Storage')]:
    text(x+37,y,title)
# Wi-Fi
for r in [9,16]:
    d.arc(points(47-r,458-r,47+r,458+r),222,318,mint,width=10)
disc(47,457,2.25,mint)
# Globe
rect((282,438,304,460),11)
d.ellipse(points(288,438,298,460),outline=mint,width=8)
line((283,449,303,449),width=1.9)
# Battery
rect((34,570,58,586),3)
line((61,576,61,580))
# Thermometer
rect((290,566,297,584),3)
disc(293.5,584,6.2,mint)
disc(293.5,584,4.2,night)
disc(293.5,584,2.1,mint)
line((293.5,575,293.5,584),width=1.7)
# RAM and disk
rect((34,705,60,720),2)
for x in [39,44,49,54]:
    line((x,710,x,714),width=2)
    line((x,720,x,723),width=2)
for y in [706,719]:
    d.ellipse(points(281,y-5,305,y+5),outline=mint,width=8)
d.rectangle(points(281,714,305,719),night)
for x in [282,304]:
    line((x,706,x,719),width=2)
d.arc(points(281,707,305,717),0,180,mint,width=8)
# Uptime
rect((35,852,57,874),11)
line((46,856,46,863,51,866))
text(70,863,'Uptime')
text(35,917,'Linux',20,500,'#93a4bf')
art = art.resize((W,H),Image.Resampling.LANCZOS)
Path('wall.rgb').write_bytes(art.tobytes())

# Glyphs carry baseline offsets, advance and coverage. No fonts needed at runtime.
with open('type.dat','wb') as out:
    for size, weight in [(116,510),(25,500),(34,600),(28,570),(20,520),(18,560)]:
        f=font(size,weight)
        for char in ''.join(map(chr,range(32,127)))+'°':
            x0,y0,x1,y1 = f.getbbox(char,anchor='ls')
            w,h=math.ceil((x1-x0)/S)+4,math.ceil((y1-y0)/S)+4
            img=Image.new('L',(w*S,h*S))
            ImageDraw.Draw(img).text((2*S-x0,2*S-y0),char,255,font=f,anchor='ls')
            out.write(struct.pack('bbBBB',round(x0/S)-2,round(y0/S)-2,w,h,round(f.getlength(char)/S)))
            out.write(img.resize((w,h),Image.Resampling.LANCZOS).tobytes())
