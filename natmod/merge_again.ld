/* Add the list of places to fill in to a module merge.ld has laid out. It
   comes last, so nothing it lists moves. */
SECTIONS
{
  .literal 0 : { *(.literal .literal.*) }
  .text 0 : { *(.text .text.*) }
  .rodata 0 : { *(.rodata .rodata.* .srodata .srodata.*) }
  .data.rel.ro 0 : { *(.data.rel.ro .data.rel.ro.*) }
  .bss 0 : { *(.bss .bss.*) }
}
