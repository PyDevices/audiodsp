/* Merge every object of one native module into one section of each kind, with
   a name at the start of the two that build.py patches. Xtensa's literal
   pools stay apart from its code. */
SECTIONS
{
  .literal 0 : { *(.literal .literal.*) }
  .text 0 : { *(.text .text.*) }
  .rodata 0 : { natmod_rodata = .; *(.rodata .rodata.* .srodata .srodata.*) }
  .data.rel.ro 0 : { natmod_relro = .; *(.data.rel.ro .data.rel.ro.*) }
  .bss 0 : { *(.bss .bss.* .sbss .sbss.* COMMON) }
}
