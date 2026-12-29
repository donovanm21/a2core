.section .rodata
.global wallpaper
wallpaper:
.incbin "wall.rgb"
.global atlas
atlas:
.incbin "type.dat"
.section .note.GNU-stack,"",%progbits
