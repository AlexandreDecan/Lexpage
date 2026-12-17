from collections import Counter

from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BlogPost


class EmptyQueryException(APIException):
    status_code = 400
    default_detail = "Empty query"


class TagsListView(APIView):
    """
    Autocomplete-feature for the tags.
    """

    def get_queryset(self):
        query = self.request.query_params.get("query")

        if not query:
            raise EmptyQueryException

        return BlogPost.objects.published().filter(tags__icontains=query)

    def get(self, request):
        query = request.query_params.get("query")
        # Number of posts for each matching tag, most used tags first
        count = Counter(tag for post in self.get_queryset() for tag in post.tags.split() if query in tag)
        suggestions = [{"value": tag, "data": nb} for tag, nb in count.most_common()]
        return Response({"query": query, "suggestions": suggestions})
