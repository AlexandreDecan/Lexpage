from django.template import Library, Node, TemplateSyntaxError

register = Library()

# Maximal number of consecutive pages, with the current one, on small screens
SMALL_SCREEN_ITEMS = 5


class _SlicedPaginator:
    def __init__(self, curpage, npages, maxpages_items):
        self.curpage = int(curpage)
        self.npages = int(npages)
        self.maxpages_items = int(maxpages_items)
        assert 1 <= self.curpage <= self.npages, f"{self.curpage} {self.npages}"
        assert self.maxpages_items > 0
        assert self.maxpages_items % 2 == 1, (
            "Only uneven maxpages_items supported. Unclear how to be presented otherwise."
        )
        self.max_prev_items = (self.maxpages_items - 1) // 2
        self.max_next_items = self.max_prev_items

    def __repr__(self):
        return f"_SlicedPaginator(curpage={self.curpage}, npages={self.npages}, maxpages_items={self.maxpages_items})"

    def _build_full_list(self):
        """Build a full list of pages."""
        if self.npages <= self.maxpages_items:
            return list(range(1, self.npages + 1))
        pages = list(range(self.curpage - self.max_prev_items, self.curpage + self.max_next_items + 1))
        while pages and pages[0] < 1:
            pages.append(pages[-1] + 1)
            del pages[0]
        while pages and pages[-1] > self.npages:
            pages.insert(0, pages[0] - 1)
            del pages[-1]
        return pages

    def prev_pages(self):
        """Get the previous pages."""
        return [x for x in self._build_full_list() if x < self.curpage]

    def hidden_prev_pages(self):
        """Check if the previous pages where sliced."""
        prev_pages = self.prev_pages()
        return len(prev_pages) > 0 and prev_pages[0] > 1

    def next_pages(self):
        """Get the next pages."""
        return [x for x in self._build_full_list() if x > self.curpage]

    def hidden_next_pages(self):
        """Check if the next pages where sliced."""
        next_pages = self.next_pages()
        return len(next_pages) > 0 and next_pages[-1] < self.npages

    def _visible_pages(self):
        """Get the pages around the current one, with the first and the last ones."""
        pages = {1, *self._build_full_list(), self.npages}
        # An ellipsis would not be shorter than the only page it hides
        return sorted(pages | {page + 1 for page in pages if page + 2 in pages})

    def _small_visible_pages(self):
        """Same as _visible_pages for small screens, without more than SMALL_SCREEN_ITEMS consecutive pages."""
        pages = _SlicedPaginator(
            self.curpage, self.npages, min(SMALL_SCREEN_ITEMS, self.maxpages_items)
        )._build_full_list()
        # Next to the first or to the last page, which is always visible: include it instead of adding it
        if pages[0] == 2:
            pages = [page - 1 for page in pages]
        elif pages[-1] == self.npages - 1:
            pages = [page + 1 for page in pages]
        return sorted({1, *pages, self.npages})

    def items(self):
        """
        Get the pages, and the ellipses between them (whose page is None), with the CSS classes that hide them on the
        screens they are not made for: less pages are displayed on the small ones.
        """
        large = self._visible_pages()
        small = self._small_visible_pages()

        def hidden_after(pages, page):
            return page in pages and page != self.npages and page + 1 not in pages

        def item(page, on_large, on_small):
            return {
                "page": page,
                "css": "" if on_large and on_small else "d-none d-md-block" if on_large else "d-md-none",
            }

        items = []
        for page in sorted({*large, *small}):
            items.append(item(page, page in large, page in small))
            ellipsis = hidden_after(large, page), hidden_after(small, page)
            if any(ellipsis):
                items.append(item(None, *ellipsis))
        return items


class _PaginatorSliceNode(Node):
    def __init__(self, context_name, paginatorname, maxpages_items):
        self.context_name = context_name
        self.paginatorname = paginatorname
        self.maxpages_items = maxpages_items

    def render(self, context):
        sliced_paginator = _SlicedPaginator(
            context[self.paginatorname].number, context[self.paginatorname].paginator.num_pages, self.maxpages_items
        )
        context[self.context_name] = sliced_paginator
        return ""


def _get_errstr(tag_name):
    return f"{tag_name} takes the syntax: {tag_name} paginator_page max_items as context_variable"


@register.tag
def sliced_pagination(parser, token):
    """
    Slices a paginator.

    Syntax:
    {% sliced_pagination page 5 as sliced_paginator %}

    where
     - page is an instance of the Django `Page` class.
     - max_items are the number of items to be shown in total. Ie., 5 will yield
        << 1 2 3 4 5 ... >>
       or
        << ... 4 5 6 7 8 ... >>
       or
        << ... 10 11 12 13 15 >>
       Currently only uneven numbers are supported for this parameter due to
       have even lists of pages on both sides.

    Sample syntax to use the sliced paginator:
    {% if sliced_paginator.hidden_prev_pages %}
    ...
    {% endif %}
    {% for pageno in sliced_paginator.prev_pages %}
        <a href="?page={{ pageno }}">{{ pageno}}</a>
    {% endfor %}
    <a href="#" class="current">{{ page.number }}</a>
    {% for pageno in sliced_paginator.next_pages %}
        <a href="?page={{ pageno }}">{{ pageno}}</a>
    {% endfor %}
    {% if sliced_paginator.hidden_next_pages %}
    ...
    {% endif %}

    Produces:
    ...           # only shown if needed
    <a href="?page=3">3</a>
    <a href="?page=4">4</a>
    <a href="#" class="current">5</a>
    <a href="?page=6">6</a>
    <a href="?page=7">7</a>
    ...           # only shown if needed

    """
    bits = token.split_contents()
    if len(bits) != 5 or bits[3] != "as":
        raise TemplateSyntaxError(_get_errstr(bits[0]))
    _, paginatorname, max_items, _, context_name = bits
    return _PaginatorSliceNode(context_name, paginatorname, max_items)
