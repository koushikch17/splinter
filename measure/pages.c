/* CRC32C with the processor's own instruction, without the usual turning at the start and the end: so it is linear,
   and the sum of two pages is the sum of their checksums. */
#include <stdint.h>
#include <string.h>

uint32_t sum_of(const unsigned char *data, long size)
{
	uint64_t sum = 0, word;

	for (long at = 0; at < size; at += 8) {
		memcpy(&word, data + at, 8);
		sum = __builtin_ia32_crc32di(sum, word);
	}
	return sum;
}
