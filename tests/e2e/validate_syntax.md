# Validating Operations Syntax

## `const`

Literal values.

```uir
%1 = 7
%2 = true
%3 = -7
%4 = 0xff
```

Invalid cases:

```uir
# error: "CONST cannot be used directly"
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
%5 = param [] slot=007 dtype=i32 addrspace=ALU
%6 = param [] slot=1 dtype=bool addrspace=ALU
```

The following cases are invalid:

```uir
# error: "param expected input kind stack at position 1, got i32"
%1 = param 0 slot=0 dtype=i32 addrspace=ALU

# error: "param is missing slot"
%2 = param [] dtype=i32 addrspace=ALU

# error: "param sets slot more than once"
%3 = param [] slot=0 slot=1 dtype=i32 addrspace=ALU

# error: "param addrspace must be ALU, got ALU2"
%4 = param [] slot=0 dtype=i32 addrspace=ALU2

# error: "param input is missing at position 0"
%5 = param slot=0 dtype=i32 addrspace=ALU

# error: "param expected input kind stack at position 2, got i32"
%6 = param [] 5 slot=0 dtype=i32 addrspace=ALU

# error: "param only takes 2 inputs, got 3 inputs"
%7 = param [] [] [] slot=0 dtype=i32 addrspace=ALU

# error: "param is missing addrspace"
%8 = param [] slot=0 dtype=i32

# error: "slot must be an unsigned decimal, got x"
%9 = param [] slot=x dtype=i32 addrspace=ALU

# error: "param is missing dtype"
%10 = param [] slot=0 addrspace=ALU

# error: "param dtype must be i32 or bool, got f32"
%11 = param [] slot=0 dtype=f32 addrspace=ALU

# error: "param does not accept attribute foo"
%12 = param [] slot=0 dtype=i32 addrspace=ALU foo=bar

# error: "TODO: shape must be [] in week 1"
%13 = param [1] slot=0 dtype=i32 addrspace=ALU

# error: "limits must have 2 items, got 0"
%14 = param [] [] slot=0 dtype=i32 addrspace=ALU

# error: "limits must have 2 items, got 3"
%15 = param [] [1 2 3] slot=0 dtype=i32 addrspace=ALU

# error: "param limits must be i32 literals"
%16 = param [] [true 2] slot=0 dtype=i32 addrspace=ALU

# error: "param limits must be bool literals"
%17 = param [] [0 1] slot=0 dtype=bool addrspace=ALU

# error: "param limits must be i32 literals"
%18 = param [] [0 %1] slot=0 dtype=i32 addrspace=ALU

# error: "param low limit is greater than high limit"
%19 = param [] [5 1] slot=0 dtype=i32 addrspace=ALU

# error: "param low limit is greater than high limit"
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
%6 = call %2 %4
```

Invalid cases:

```uir
%1 = add 1 1
# error: "argument provided for slot 0 but there's no parameter expected here"
%2 = call %1 1

# error: "call input is missing at position 0"
%3 = call

# error: "call does not accept attribute foo"
%4 = call %1 1 foo=bar

# error: "Name 9 is not defined"
%5 = call %1 %9
```

## add

```uir
%1 = add 1 1
%2 = param [] slot=0 dtype=i32 addrspace=ALU
%3 = add %2 -1
%4 = add %3 0xff
```

Invalid cases:

```uir
# error: "add input is missing at position 1"
%1 = add 1
# error: "add only takes 2 inputs, got 3 inputs"
%2 = add 1 1 1
# error: "add input is missing at position 0"
%2 = add
# error: "add does not accept attribute foo"
%4 = add 1 1 foo=bar
# error: "Name 9 is not defined"
%5 = add %9 1
```

## mul

```uir
%1 = mul 2 3
%2 = param [] slot=0 dtype=i32 addrspace=ALU
%3 = mul %2 %2
```

Invalid cases:

```uir
# error: "mul input is missing at position 1"
%1 = mul 2
# error: "mul only takes 2 inputs, got 3 inputs"
%2 = mul 2 3 4
# error: "mul does not accept attribute foo"
%3 = mul 2 3 foo=bar
# error: "Name 9 is not defined"
%4 = mul %9 3
```

## max

```uir
%1 = max -5 3
%2 = max true false
```

Invalid cases:

```uir
# error: "max input is missing at position 0"
%1 = max
# error: "max only takes 2 inputs, got 3 inputs"
%2 = max 1 2 3
# error: "max does not accept attribute foo"
%3 = max 1 2 foo=bar
# error: "Name 9 is not defined"
%4 = max 1 %9
```

## div

```uir
%1 = div -7 2
%2 = div 7 0
```

Invalid cases:

```uir
# error: "div input is missing at position 1"
%1 = div 7
# error: "div only takes 2 inputs, got 3 inputs"
%2 = div 7 2 1
# error: "div does not accept attribute foo"
%3 = div 7 2 foo=bar
# error: "Name 9 is not defined"
%4 = div %9 2
```

## mod

```uir
%1 = mod -7 2
%2 = mod 7 -2
```

Invalid cases:

```uir
# error: "mod input is missing at position 1"
%1 = mod 7
# error: "mod only takes 2 inputs, got 3 inputs"
%2 = mod 7 2 1
# error: "mod does not accept attribute foo"
%3 = mod 7 2 foo=bar
# error: "Name 9 is not defined"
%4 = mod 7 %9
```

## xor

```uir
%1 = xor 5 3
%2 = xor true true
%3 = xor -1 0xff
```

Invalid cases:

```uir
# error: "xor input is missing at position 1"
%1 = xor 5
# error: "xor only takes 2 inputs, got 3 inputs"
%2 = xor 5 3 1
# error: "xor does not accept attribute foo"
%3 = xor 5 3 foo=bar
# error: "Name 9 is not defined"
%4 = xor %9 3
```

## shl

```uir
%1 = shl 1 33
%2 = shl -3 4
```

Invalid cases:

```uir
# error: "shl input is missing at position 1"
%1 = shl 1
# error: "shl only takes 2 inputs, got 3 inputs"
%2 = shl 1 2 3
# error: "shl does not accept attribute foo"
%3 = shl 1 2 foo=bar
# error: "Name 9 is not defined"
%4 = shl 1 %9
```

## cmplt

```uir
%1 = cmplt 1 2
%2 = cmplt false true
%3 = param [] slot=0 dtype=i32 addrspace=ALU
%4 = cmplt %3 0
```

Invalid cases:

```uir
# error: "cmplt input is missing at position 1"
%1 = cmplt 1
# error: "cmplt only takes 2 inputs, got 3 inputs"
%2 = cmplt 1 2 3
# error: "cmplt does not accept attribute foo"
%3 = cmplt 1 2 foo=bar
# error: "Name 9 is not defined"
%4 = cmplt %9 2
```

## where

Takes the condition, the value for true and the value for false.

```uir
%1 = where true 1 2
%2 = param [] slot=0 dtype=bool addrspace=ALU
%3 = where %2 %2 false
```

Invalid cases:

```uir
# error: "where input is missing at position 2"
%1 = where true 1
# error: "where only takes 3 inputs, got 4 inputs"
%2 = where true 1 2 3
# error: "where does not accept attribute foo"
%3 = where true 1 2 foo=bar
# error: "Name 9 is not defined"
%4 = where %9 1 2
```

## assert

Compares x with an expected literal or stack of literals of the same dtype and shape.

```uir
%1 = assert 1 1
# error: "Types bool, (), [0, 1] and i32, (), [1, 1] are not compatible"
%2 = assert %1 1
# error: "Name 2 is not defined"
%3 = assert %2 true
# error: "Name 2 is not defined"
%4 = assert %2 []
```

Invalid cases:

```uir
# error: "assert input is missing at position 1"
%1 = assert 1
# error: "assert only takes 2 inputs, got 3 inputs"
%2 = assert 1 1 1
# error: "assert input is missing at position 0"
%3 = assert
# error: "assert expected input kind bool or i32 or stack at position 2, got reference"
%4 = assert %1 %1
# error: "assert does not accept attribute foo"
%5 = assert 1 1 foo=bar
# error: "Name 9 is not defined"
%6 = assert %9 1
```

## stack

```uir
%1 = stack 1 2 3
%2 = stack true false
%3 = stack 7
```

Invalid cases:

```uir
# error: "STACK elements cannot be empty"
%1 = stack
# error: "stack does not accept attribute foo"
%2 = stack 1 2 foo=bar
# error: "Name 9 is not defined"
%3 = stack %9 1
```

## index

Takes a vector and an index.

```uir
%1 = index [10 20 30] 1
%2 = stack 10 20 30
%3 = index %2 0
%4 = param [] [0 2] slot=0 dtype=i32 addrspace=ALU
%5 = index [10 20 30] %4
```

Invalid cases:

```uir
# error: "index input is missing at position 1"
%1 = index [10 20 30]
# error: "index only takes 2 inputs, got 3 inputs"
%2 = index [10 20 30] 1 2
# error: "index expected input kind reference or stack at position 1, got i32"
%3 = index 5 0
# error: "index does not accept attribute foo"
%4 = index [10 20 30] 1 foo=bar
# error: "Name 9 is not defined"
%5 = index %9 1
```

## cast

Takes one input and the target dtype.

```uir
%1 = cast 5 dtype=bool
%2 = cast true dtype=i32
%3 = cast 1 dtype=i32
```

Invalid cases:

```uir
# error: "cast is missing dtype"
%1 = cast 5
# error: "cast dtype must be i32 or bool, got f32"
%2 = cast 5 dtype=f32
# error: "cast input is missing at position 0"
%3 = cast dtype=bool
# error: "cast only takes 1 inputs, got 2 inputs"
%4 = cast 5 6 dtype=bool
# error: "cast does not accept attribute foo"
%5 = cast 5 dtype=bool foo=bar
# error: "cast sets dtype more than once"
%6 = cast 5 dtype=bool dtype=i32
# error: "Name 9 is not defined"
%7 = cast %9 dtype=bool
```

## Names

A name can only be defined once.

```uir
%1 = 1
# error: "Name 1 is already defined"
%1 = 2
```
