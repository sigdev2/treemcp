#include "cache.h"

void reset()
{
    Cache::clear();
}

template<class T>
void flush(T& other)
{
    other.clear();
}
