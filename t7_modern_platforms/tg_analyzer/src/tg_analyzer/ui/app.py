from datetime import datetime
from typing import Any, Callable, Literal
import requests
from tg_analyzer.config import CONF
from tg_analyzer.dto import ChannelAnalyticsDTO, ChannelNotFoundError, PostDTO, PostType, PartOfSpeech
import streamlit as st
from tg_analyzer.ui.api_client import ApiBackendClient
import plotly.express as px
import plotly.graph_objects as go
from typing import Mapping

@st.cache_resource
def get_api_client(): return ApiBackendClient(base_url=CONF.api_base_url)

class _Tables:
    POST_TYPE_LABELS = {
        PostType.TEXT: "Текст",
        PostType.PHOTO: "Фото",
        PostType.MEDIA: "Медиа",
        PostType.OTHER: "Другое",
    }

    POS_LABELS = {
        PartOfSpeech.NOUN: "Существительные",
        PartOfSpeech.VERB: "Глаголы",
        PartOfSpeech.ADJECTIVE: "Прилагательные",
        PartOfSpeech.ADVERB: "Наречия",
        PartOfSpeech.OTHER: "Не определено",
    }
    DAYS_LABELS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
    HOURS_LABELS = [f"{h:02d}:00" for h in range(24)]


def fmt(value: int | float, decimals: int = 1) -> str:
    is_int = isinstance(value, int)
    s = f"{int(value):,}" if is_int else f"{value:,.{decimals}f}"
    return s.replace(",", " ")

def fmt_compact(num: int | float, decimals: int = 1) -> str:
    for suffix, border in (("B", 1_000_000_000), ("M", 1_000_000), ("K", 1_000)):
        if abs(num) >= border:
            value = f"{num / border:.1f}".rstrip("0").rstrip(".")
            return f"{value}{suffix}"
    return fmt(num, decimals)

class _Diagrams:
    @classmethod
    def draw_header(cls, title:str, help:str|None, has_data:bool):
        st.markdown(title, help=help)
        if not has_data:
            st.caption("Нет данных для отображения")
        return has_data

    @classmethod
    def draw_treemap(cls, data: dict, title: str, help: str, decimals: int):
        if not cls.draw_header(title, help, bool(data)): return

        keys_list = list(data.keys())
        values_list = list(data.values())

        fig_tree = go.Figure(
            go.Treemap(
                labels=keys_list,
                parents=[""] * len(keys_list),
                values=values_list,
                marker=dict(
                    colors=values_list,
                    colorscale="Blues",
                    showscale=False,
                ),
                textinfo="label",
                hovertemplate=f"%{{label}}: %{{value:.{decimals}f}}<extra></extra>",
            )
        )
        fig_tree.update_layout(
            margin=dict(t=20, l=0, r=0, b=20),
        )
        st.plotly_chart(fig_tree, width="stretch")

    @classmethod
    def draw_donut_chart(cls, data: dict, labels_mapper: Callable[[Any], str], title: str, help:str|None, decimals: int, height: int | None = None):
        if not cls.draw_header(title, help, bool(data)): return

        labels = [labels_mapper(k) for k in data.keys()]
        values = list(data.values())

        fig = go.Figure(
            go.Pie(
                labels=labels,
                values=values,
                hole=0.5,
                textposition="inside",
                textinfo="percent",
                hovertemplate=f"%{{label}}: %{{value:.{decimals}f}}<extra></extra>",
            )
        )
        fig.update_layout(height=height, margin=dict(t=0, l=0, r=0, b=0))
        st.plotly_chart(fig, width="stretch")

    @classmethod
    def draw_progress_table(cls, data: dict[str, int | float], title: str, key_label: str, value_label: str, color: str, key_width: Literal["small", "medium", "large"] = "medium", help: str | None = None):
        if not cls.draw_header(title, help, bool(data)): return

        rows = [{key_label: k, value_label: v} for k, v in data.items()]
        max_val = max(data.values())

        st.data_editor(
            rows,
            disabled=True,
            hide_index=True,
            width="stretch",
            column_config={
                key_label: st.column_config.TextColumn(
                    label=key_label,
                    width=key_width,
                ),
                value_label: st.column_config.ProgressColumn(
                    label=value_label,
                    format="%d",
                    min_value=0,
                    max_value=max_val if max_val > 0 else 1,
                    color=color,
                ),
            },
        )

    @classmethod
    def draw_grid(cls, data: dict[str, int], title: str, cols_count: int, max_items: int, help: str | None = None):
        if not _Diagrams.draw_header(title, help, bool(data)):
            return

        total = sum(data.values())
        cols = st.columns(cols_count)

        for ind, (val, count) in enumerate(data.items()):
            if ind>=max_items: break
            percent = (count / total) * 100
            with cols[ind % cols_count]:
                with st.container(border=True):
                    st.markdown(
                        f'<span title="Использовано раз: {count} из {total}" style="cursor: help;">'
                        f'<strong>{val} &nbsp; {percent:.1f}%</strong>'
                        f'</span>',
                        unsafe_allow_html=True,
                    )

    @classmethod
    def draw_heatmap(cls, data: list[list[int | float]], x_labels: list[str], y_labels: list[str], title: str, hover_label: str, color_title: str, color_scale: str, dtick: int = 2, help: str | None = None):
        if not cls.draw_header(title, help, bool(data)): return

        fig = px.imshow(
            data,
            labels=dict(x="", y="", color=color_title),
            x=x_labels,
            y=y_labels,
            color_continuous_scale=color_scale,
            # aspect="auto"
        )
        fig.update_layout(
            xaxis=dict(tickmode="linear", dtick=dtick),
            margin=dict(t=0, l=0, r=0, b=0),
            coloraxis_showscale=True,
        )
        fig.update_traces(
            hovertemplate=f"%{{y}}, %{{x}} - {hover_label}: %{{z}}<extra></extra>"
        )
        st.plotly_chart(fig, width="stretch")

    @classmethod
    def draw_message(cls, post:PostDTO, username:str):
        m = post.metrics
        with st.container(border=True):
            if post.text:
                st.markdown(post.text)
            else:
                st.caption(f"*(Пост не содержит текст)*")

            top_reactions = sorted(m.reactions.items(), key=lambda item: item[1], reverse=True)

            reactions_str = " &nbsp; ".join(f"{emoji} {fmt_compact(count)}" for emoji, count in top_reactions)
            activity = f"👁️{fmt_compact(m.views)} 🔁{fmt_compact(m.forwards)} 💬{fmt_compact(m.comments_count)}"

            pub_date = f"{post.published_at:%d.%m.%Y %H:%M}"
            ed_marker =  f" ✏️" if post.edited_at else ""
            post_url = f"https://t.me/{username}/{post.tg_post_id}"
            link = f"[{pub_date}]({post_url}){ed_marker}"

            items = [reactions_str, activity, link]
            st.caption(" | ".join(it for it in items if it))


def draw_channel_info(report: ChannelAnalyticsDTO):
    if report.minmax_date:
        min_d, max_d = report.minmax_date
        st.badge(f"Период анализа: {min_d:%d.%m.%Y} - {max_d:%d.%m.%Y} ({fmt((max_d - min_d).days)} дн.)", icon=":material/date_range:")

    st.header(f"📢 {report.title}")

    usernames = " | ".join(f"@{u}" for u in report.usernames) or "без публичного @username"
    st.caption(f"🔗 {usernames} `{report.tg_id}`")

    #st.markdown("### 📌 Общая информация")
    col1, col2 = st.columns(2)
    col1.metric("Аудитория канала", fmt(report.subscribers_count))
    col2.metric("Всего рассмотрено постов", f"{fmt(report.posts_count)}", 
                help=f"Сгруппированное число постов (как видит пользователь). {fmt(report.raw_posts_count)} - количество сообщений, согласно Telegram API")


def draw_audience(report: ChannelAnalyticsDTO):
    st.markdown("### 📈 Охват и интерес") 
    m1, m2, m3 = st.columns(3)
    m1.metric("Среднее число просмотров на пост", fmt(report.avg_views, 1))
    m2.metric("Читаемость аудитории", f"{fmt(report.read_percent, 2)}%", help="Рассчитывается как процент среднего числа просмотров на пост от общего числа подписчиков (ERR)")
    m3.metric("Вовлеченность аудитории", f"{fmt(report.interaction_percent, 2)}%", help="Рассчитывается как процент суммы всех реакций, репостов и комментариев от общего числа просмотров (ER)")
    _Diagrams.draw_grid(report.top_reactions, "**⭐ Реакции пользователей**", 3, 9, "Рейтинг наиболее часто встречаемых реакций под публикациями канала")


def draw_nlp(report: ChannelAnalyticsDTO):
    st.markdown("### 🧠 Лингвистика")
    col1, col2, col3 = st.columns(3)

    col1.metric(
        label="Среднее число слов на пост",
        value=fmt(report.avg_words_count, 1),
        help="Рассчитывается как среднее количество слов в публикациях, содержащих текст"
    )

    col2.metric(
        label="Лексическое разнообразие",
        value=f"{fmt(report.avg_lexical_diversity, 1)}%",
        help="Рассчитывается как процент уникальных слов от общего количества слов в постах"
    )
    
    col3.metric(
        label="Доля служебных слов",
        value=f"{fmt(report.avg_water_percentage, 1)}%",
        help="Рассчитывается как процент стоп-слов, союзов и предлогов от общего числа слов. Чем ниже показатель, тем выше плотность информации"
    )

    col1, col2 = st.columns(2)

    with col1:
        _Diagrams.draw_treemap(
            data=report.top_keywords,
            title="Ключевые слова канала",
            help="Размер блока определяет статистическую значимость слова. Используется алгоритм TF-IDF",
            decimals=3,
        ) 

    with col2:
        _Diagrams.draw_donut_chart(report.pos_distrib, lambda s:_Tables.POS_LABELS.get(s,s), "Морфология", help=None, decimals=0)

def draw_content(report: ChannelAnalyticsDTO):
    st.markdown("### 📝 Контент")
    col1, col2 = st.columns(2)
    with col1:
        _Diagrams.draw_donut_chart(report.post_types_count, lambda s:_Tables.POST_TYPE_LABELS.get(s,s), "**Распределение**", help=None, decimals=0)
    with col2:
        _Diagrams.draw_progress_table(
            data=report.top_hashtags,
            title="**#️⃣ Встречаемые хештеги**",
            key_label="Хештег",
            value_label="Упоминаний",
            color="blue",
            key_width="medium",
            help="Рейтинг наиболее часто встречаемых хештегов в публикациях канала",
        )
    
    st.space("small")
    col1, col2 = st.columns(2)
    
    with col1:
        _Diagrams.draw_progress_table(
            data=report.top_users,
            title="**👥 Упоминаемые профили**",
            key_label="Профиль",
            value_label="Упоминаний",
            color="green",
            key_width="medium",
            help="Рейтинг наиболее часто упоминаемых профилей в публикациях канала",
        )
        
    with col2:
        _Diagrams.draw_progress_table(
            data=report.top_urls,
            title="**🌐 Упоминаемые ссылки**",
            key_label="Домен",
            value_label="Упоминаний",
            color="red",
            key_width="medium",
            help="Рейтинг наиболее часто упоминаемых ссылок в публикациях канала",
        )



def draw_top_posts(report: ChannelAnalyticsDTO):
    COUNT = 5
    st.markdown(f"### 🏆 Топ-{COUNT} публикаций")
    if len(report.usernames)>0:
        for post in report.top_posts[:COUNT]:
            _Diagrams.draw_message(post, report.usernames[0])

def draw_activity(report: ChannelAnalyticsDTO):
    st.markdown("### ⚡ Активность")

    posts_day = report.posts_per_day

    col1, col2, col3 = st.columns(3)
    col1.metric("Постов в день", fmt(posts_day, 2))
    col2.metric("Постов в неделю", fmt(posts_day * 7, 1))
    col3.metric("Постов в месяц", fmt(posts_day * 30, 1))

    theor_total = report.posts_count + report.deleted_posts_count
    if theor_total > 0:
        del_total = report.deleted_posts_count
        del_percent = del_total / theor_total * 100
        st.badge(
            f"Среди {fmt(theor_total)} постов приблизительно удалено ≤ {fmt(del_total)} ({fmt(del_percent,1)}%)",
            icon=":material/delete:"
        )

    _Diagrams.draw_heatmap(
        data=report.heatmap_matrix,
        x_labels=_Tables.HOURS_LABELS,
        y_labels=_Tables.DAYS_LABELS,
        title="**Частота публикаций**",
        hover_label="Постов",
        color_title="Постов",
        color_scale="Purples",
        dtick=2,
        help=None,
    )

def draw_report(report:ChannelAnalyticsDTO):
    draw_channel_info(report)
    st.divider()
    draw_audience(report)
    st.divider()
    draw_nlp(report)
    st.divider()
    draw_content(report)
    st.divider()
    draw_activity(report)
    st.divider()
    draw_top_posts(report)    

def draw_input_bar():
    with st.sidebar:
        st.header("Входные данные")
        username = st.text_input(
            label="Введите @username или ссылку на канал:",
            placeholder="@username или t.me/username",
        )
        pressed = st.button("Провести анализ", type="primary", width="stretch")
        return username if pressed else None

def draw_validate_result(username:str):
    username = username.strip()
    if not username:
        st.warning("⚠️ Пожалуйста, введите @username или ссылку на Telegram-канал")
        return False
    return True

def do_analysis(username:str):
    st.session_state["report"] = None
    client = get_api_client()
    try:
        with st.spinner("🔄 Шаг 1/2: Синхронизация данных с Telegram..."):
            sync_result = client.sync_channel(username)

        rows_affected = sync_result.get("rows_affected", 0)
        if rows_affected == -1:
            st.toast("Данные в базе актуальны, запрос к Telegram не потребовался.", icon="⚡")
        else:
            st.toast(f"База данных обновлена! Затронуто записей: {rows_affected}", icon="📥")

        with st.spinner("🧠 Шаг 2/2: Сбор аналитического отчета..."):
            st.session_state["report"] = client.get_analytics(username, st.context.timezone or "UTC")

    except ChannelNotFoundError as e:
        st.warning(f"🔍 Канал не найден: {e.username}")
    except ValueError as e:
        st.error(f"❌ Ошибка валидации: {e}")
    except requests.exceptions.ConnectionError:
        st.error("🔌 Нет соединения с сервером.")
    except requests.exceptions.Timeout:
        st.error("⏳ Сервер слишком долго отвечает. Попробуйте повторить запрос.")
    except requests.exceptions.RequestException:
        st.error("💥 Внутренняя ошибка сервера при обработке запроса.")    

def main():
    st.set_page_config(
        page_title="TG Analyzer",
        page_icon="📊",
        layout="wide",
    )
    if "report" not in st.session_state:
        st.session_state["report"] = None

    st.title("TG Analyzer - современная платформа для анализа Telegram-каналов")

    username = draw_input_bar()

    if username is not None and draw_validate_result(username):
        do_analysis(username)
    
    if st.session_state["report"] is not None:
        draw_report(st.session_state["report"])

    st.caption("TG Analyzer v.0.1.0 | Created by [Pavel314](https://github.com/pavel314) 2026.12.03")
    
if __name__ == "__main__":
    main()