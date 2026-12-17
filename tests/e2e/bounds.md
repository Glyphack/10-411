# Bounds Checks

## index

The index position must stay inside the vector for every value it can have.

```uir
%1 = index [10 20 30] 0
%2 = index [10 20 30] 2
%3 = param [] [0 2] slot=0 dtype=i32 addrspace=ALU
%4 = index [10 20 30] %3
%5 = call %4 1
```

Positions that can fall outside the vector:

```uir
# error: "index position bounds [3, 3] do not fit vector length 3"
%1 = index [10 20 30] 3
# error: "index position bounds [-1, -1] do not fit vector length 3"
%2 = index [10 20 30] -1
%3 = param [] [0 3] slot=0 dtype=i32 addrspace=ALU
# error: "index position bounds [0, 3] do not fit vector length 3"
%4 = index [10 20 30] %3
%5 = param [] slot=1 dtype=i32 addrspace=ALU
# error: "index position bounds [-2147483648, 2147483647] do not fit vector length 3"
%6 = index [10 20 30] %5
```

## call

Each argument must fit inside the limits of the param for its slot.

```uir
%1 = param [] [0 2] slot=0 dtype=i32 addrspace=ALU
%2 = add %1 1
%3 = call %2 0
%4 = call %2 2
%5 = param [] [1 2] slot=0 dtype=i32 addrspace=ALU
%6 = call %2 %5
```

Arguments that can fall outside the limits:

```uir
%1 = param [] [0 2] slot=0 dtype=i32 addrspace=ALU
%2 = add %1 1
# error: "call argument 0 bounds [3, 3] do not fit param limits [0, 2]"
%3 = call %2 3
# error: "call argument 0 bounds [-1, -1] do not fit param limits [0, 2]"
%4 = call %2 -1
%5 = param [] [0 5] slot=0 dtype=i32 addrspace=ALU
# error: "call argument 0 bounds [0, 5] do not fit param limits [0, 2]"
%6 = call %2 %5
%7 = param [] slot=0 dtype=i32 addrspace=ALU
# error: "call argument 0 bounds [-2147483648, 2147483647] do not fit param limits [0, 2]"
%8 = call %2 %7
%9 = call %2 0
# error: "call argument 0 bounds [1, 3] do not fit param limits [0, 2]"
%10 = call %2 %9
```
