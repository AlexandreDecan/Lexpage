"""
Counting of the votes: groups of equivalent answers. The season must be locked (see SeasonManager.lock_current).
"""

import unicodedata
from collections import defaultdict

from .models import Answer, AnswerGroup


def normalize(text):
    """
    Return a key that ignores case, accents and spaces.
    """
    text = unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
    return "".join(char for char in text if not unicodedata.combining(char) and not char.isspace())


def variants(answers):
    """
    Return the different texts of given answers, the most frequent first, as (text, number of answers, primary key of
    one of them). The first text is the default label of a group: "Chat" is preferred to "CHAT" and "chat".
    """
    keys = defaultdict(list)
    for answer in answers:
        keys[answer.text].append(answer.pk)
    result = [(text, len(pks), pks[0]) for text, pks in keys.items()]
    return sorted(
        result, key=lambda variant: (-variant[1], normalize(variant[0]), variant[0] != variant[0].capitalize())
    )


def group_answers(round):
    """
    Group the identical answers of a closed round. It does nothing once every answer has a group.
    """
    answers = defaultdict(list)
    for answer in Answer.objects.filter(question__round=round, group=None):
        answers[answer.question_id, normalize(answer.text)].append(answer)

    for (question_id, _), same in answers.items():
        group = AnswerGroup.objects.create(question_id=question_id, label=variants(same)[0][0])
        Answer.objects.filter(pk__in=[answer.pk for answer in same]).update(group=group)

    # There is nothing to check when nobody answered
    round.questions.filter(answers=None).update(is_counted=True)


def tidy(question):
    """
    Delete the empty groups of a question, and give the default label to those that no longer contain their label.
    """
    for group in question.groups.prefetch_related("answers"):
        texts = [text for text, *_ in variants(group.answers.all())]
        if not texts:
            group.delete()
        elif not group.is_trash and group.label not in texts:
            group.label = texts[0]
            group.save()


def set_labels(question, labels):
    """
    Choose the labels of the groups of a question, given as {primary key of the group: label}.
    """
    for pk, label in labels.items():
        question.groups.filter(pk=pk, is_trash=False).update(label=label)
    tidy(question)


def merge(question, pks):
    """
    Merge given groups into the largest one, whose label is kept.
    """
    groups = question.groups.filter(pk__in=pks, is_trash=False).prefetch_related("answers")
    if groups:
        largest = min(groups, key=lambda group: (-len(group.answers.all()), normalize(group.label)))
        question.answers.filter(group__in=groups).update(group=largest)
        tidy(question)


def discard(question, pks):
    """
    Move the answers of given groups to the trash.
    """
    trash, _ = question.groups.get_or_create(is_trash=True)
    question.answers.filter(group__in=pks).update(group=trash)
    tidy(question)


def detach(question, pk):
    """
    Move an answer, and those of its group that have the same text, to a new group.
    """
    answer = question.answers.filter(pk=pk).first()
    if answer:
        same = question.answers.filter(group=answer.group_id, text=answer.text)
        same.update(group=question.groups.create(label=answer.text))
        tidy(question)


def sorted_groups(question):
    """
    Return the groups of a question with their `size` and their `variants`: the largest first, the trash at the end.
    """
    groups = list(question.groups.prefetch_related("answers"))
    for group in groups:
        group.size = len(group.answers.all())
        group.variants = variants(group.answers.all())
    return sorted(groups, key=lambda group: (group.is_trash, -group.size, normalize(group.label)))
