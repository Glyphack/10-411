# Validating Operations Syntax

## `const`

Const requires to have only one parameter with type int or bool.

```uir
%1 = const 7
%2 = const true
```

The following cases are invalid:

```uir
# error: "const only accepts one input got 0"
%1 = const

# error: "Const only accepts int or bool"
%2 = const []

# error: "const does not accept attributes"
%3 = const 0 attr=val
```

## `param`

Const requires to have only one parameter with type int or bool.

```uir
%1 = param [] slot=0 dtype=i32 addrspace=ALU
```

The following cases are invalid:

```uir
# error: "Param only accepts stack"
%1 = param 0 slot=0 dtype=i32 addrspace=ALU
# error: "param requires addrspace=ALU slot=k dtype=t"
%2 = param [] dtype=i32 addrspace=ALU
# error: "param requires addrspace=ALU slot=k dtype=t"
%3 = param [] slot=0 slot=1 dtype=i32 addrspace=ALU
# TODO: After week one should pass
# error: "param addrspace must be ALU, but it is: ALU2"
%4 = param [] slot=0 dtype=i32 addrspace=ALU2
```
