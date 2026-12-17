# Evaluation

Blocks tagged `uir-file` are whole programs. When a block has no errors, the test runs each assert in it and fails if the values differ.

## call

```uir-file
%x = param [] slot=0 dtype=i32 addrspace=ALU
%s = add %x %x
%v = call %s 3
%t = assert %v 6
```
