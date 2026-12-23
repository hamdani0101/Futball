from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from admin.forms import NewsForm
from admin.views.auth import admin_required
from core.models.news import News


@admin_required
def news_list(request):
    page = request.GET.get("page", 1)
    query = (request.GET.get("q") or "").strip()
    hot_filter = (request.GET.get("hot") or "").strip()

    news_qs = News.objects.order_by("-created_at")

    if query:
        news_qs = news_qs.filter(
            Q(headline__icontains=query)
            | Q(shortdesc__icontains=query)
            | Q(slug__icontains=query)
            | Q(content__icontains=query)
        )

    if hot_filter == "1":
        news_qs = news_qs.filter(hot_topic=True)

    paginator = Paginator(news_qs, 20)
    page_obj = paginator.get_page(page)

    context = {
        "news": page_obj,
        "query": query,
        "hot_filter": hot_filter,
        "total_news": News.objects.count(),
        "hot_news": News.objects.filter(hot_topic=True).count(),
    }
    return render(request, "admin/news_list.html", context)


@admin_required
def news_create(request):
    form = NewsForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "News article created successfully.")
        return redirect("admin-news-list")
    return render(
        request,
        "admin/news_form.html",
        {
            "form": form,
            "title": "Add News",
            "submit_label": "Publish News",
            "subtitle": "Create a news article with rich-text content and a thumbnail image.",
            "cancel_url": "admin-news-list",
        },
    )


@admin_required
def news_update(request, pk):
    article = get_object_or_404(News, pk=pk)
    form = NewsForm(request.POST or None, request.FILES or None, instance=article)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "News article updated successfully.")
        return redirect("admin-news-list")
    return render(
        request,
        "admin/news_form.html",
        {
            "form": form,
            "object": article,
            "title": "Edit News",
            "submit_label": "Update News",
            "subtitle": "Update the article content, thumbnail, or publishing details.",
            "cancel_url": "admin-news-list",
        },
    )


@admin_required
def news_delete(request, pk):
    article = get_object_or_404(News, pk=pk)
    if request.method == "POST":
        article.delete()  # DB row only; media files are intentionally left in place.
        messages.success(request, "News article deleted successfully.")
        return redirect("admin-news-list")
    return render(
        request,
        "admin/news_confirm_delete.html",
        {
            "object": article,
            "title": "Delete News",
            "cancel_url": "admin-news-list",
        },
    )
