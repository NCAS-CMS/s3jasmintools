# Folder removal timestamp precision

DataCore returned fractional seconds in object listings but whole seconds
in the HEAD response for the same unchanged folder marker.
Comparing these timestamps exactly incorrectly prevented removal.

The final metadata check compares whole seconds when HEAD has no fractional
seconds, while retaining exact comparison when HEAD includes a fraction.
Listing snapshots retain their full precision for comparisons before deletion.
Size and ETag checks remain in place.

The checks are not atomic.
A same-second change with the same size and ETag may go undetected when HEAD
reports only whole seconds.
