# Validating Operations Syntax

## `const`

A constant is written as its literal, not as `const`.

```uir
%1 = 7
%2 = true
%3 = -7
%4 = 0xff
```

The following cases are invalid:

```uir
# error: "const is not allowed, write the literal alone"
%1 = const 7
```

## `param`

First shape and then optional limits.
Then Attributes

```uir
%1 = param [] slot=0 dtype=i32 addrspace=ALU
%2 = param [] [0 2] slot=0 dtype=i32 addrspace=ALU
%3 = param [] [-3 -3] slot=0 dtype=i32 addrspace=ALU
%4 = param [] [false true] slot=0 dtype=bool addrspace=ALU
```

The following cases are invalid:

```uir
# error: "param shape must be stack, got int"
%1 = param 0 slot=0 dtype=i32 addrspace=ALU

# error: "param is missing slot"
%2 = param [] dtype=i32 addrspace=ALU

# error: "param sets slot more than once"
%3 = param [] slot=0 slot=1 dtype=i32 addrspace=ALU

# error: "param addrspace must be ALU, got ALU2"
%4 = param [] slot=0 dtype=i32 addrspace=ALU2

# error: "param is missing shape"
%5 = param slot=0 dtype=i32 addrspace=ALU

# error: "param limits must be stack, got int"
%6 = param [] 5 slot=0 dtype=i32 addrspace=ALU

# error: "param only takes shape and limits, got 3 inputs"
%7 = param [] [] [] slot=0 dtype=i32 addrspace=ALU

# error: "param is missing addrspace"
%8 = param [] slot=0 dtype=i32

# error: "param slot must be an unsigned decimal, got x"
%9 = param [] slot=x dtype=i32 addrspace=ALU

# error: "param is missing dtype"
%10 = param [] slot=0 addrspace=ALU

# error: "param dtype must be i32 or bool, got f32"
%11 = param [] slot=0 dtype=f32 addrspace=ALU

# error: "param does not accept attribute foo"
%12 = param [] slot=0 dtype=i32 addrspace=ALU foo=bar

# error: "param TODO: shape must be [] in week 1"
%13 = param [1] slot=0 dtype=i32 addrspace=ALU

# error: "param limits must have 2 items, got 0"
%14 = param [] [] slot=0 dtype=i32 addrspace=ALU

# error: "param limits must have 2 items, got 3"
%15 = param [] [1 2 3] slot=0 dtype=i32 addrspace=ALU

# error: "param limits must be i32 literals, got bool"
%16 = param [] [true 2] slot=0 dtype=i32 addrspace=ALU

# error: "param limits must be bool literals, got int"
%17 = param [] [0 1] slot=0 dtype=bool addrspace=ALU

# error: "param limits must be i32 literals, got reference"
%18 = param [] [0 %1] slot=0 dtype=i32 addrspace=ALU

# error: "param limits low is above high"
%19 = param [] [5 1] slot=0 dtype=i32 addrspace=ALU

# error: "param limits low is above high"
%20 = param [] [true false] slot=0 dtype=bool addrspace=ALU
```

## call

Calls body f with the arguments from slot 0.

```uir
%1 = param [] slot=0 dtype=i32 addrspace=ALU
%2 = add %1 %1
%3 = call %2 1

%4 = add 1 1
%5 = call %4
```

Invalid cases:

```uir
%1 = add 1 1
# TODO: Give error there are no free slots for the argument 1
%2 = call %1 1

# error: "call is missing f"
%3 = call
```

## add

```uir
%1 = add 1 1
```

Invalid cases:

```uir
# error: "add is missing y"
%1 = add 1
# error: "add only takes x and y, got 3 inputs"
%2 = add 1 1 1
# error: "add is missing x"
%2 = add
```

## assert

Compares x with an expected literal or stack of literals of the same dtype and shape.

```uir
%1 = assert 1 1
%2 = assert %1 1
%3 = assert %2 true
%4 = assert %2 []
```

Invalid cases:

```uir
# error: "assert is missing y"
%1 = assert 1
# error: "assert only takes x and y, got 3 inputs"
%2 = assert 1 1 1
# error: "assert is missing x"
%3 = assert
# error: "assert y must be bool or int or stack, got reference"
%4 = assert %1 %1
```
