#ifndef VIRTAX_LAYOUT_H
#define VIRTAX_LAYOUT_H
/*
 * What the compiler made of the lasting records: each field's place and size.
 * split.py writes the tables. A brain whose tables differ from the shell's is
 * refused. They say nothing of what a field means, so that has a number of
 * its own. Whoever changes the order of the locks, which bucket a page is in,
 * the states of a slot or what a field means makes VIRTAX_RULES one more.
 */
#define VIRTAX_RULES 1

struct virtax_layout {
	char what[88];		/* record.field type */
	unsigned int offset;
	unsigned int size;
};

struct virtax_layout_table {
	unsigned int count;
	const struct virtax_layout *rows;
};
#endif
