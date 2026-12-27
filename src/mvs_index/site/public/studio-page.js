/* Titles stored on this site for one AniList studio ID. */
(function (root) {
  class StudioPage {
    constructor(options) {
      this.options = options;
    }

    render(studio) {
      const { element, link, card, titlePath, titleName, posterPath, homePath } = this.options;
      const section = card();
      section.classList.add("studio-page");
      section.append(link(homePath, "До тайтлів", "back-link"));
      if (!studio) {
        section.append(
          element("h1", "", "Студію не знайдено"),
          element("p", "muted", "Для цієї студії або компанії немає збережених тайтлів."),
        );
        return section;
      }

      section.dataset.anilistStudioId = String(studio.anilist_id);
      section.append(
        element("h1", "", studio.name),
        element("p", "muted", "Тайтли цієї студії або компанії, збережені на сайті."),
      );
      const titles = Array.isArray(studio.titles) ? studio.titles : [];
      const groups = [
        ["Як основна анімаційна студія", titles.filter((title) => title.is_main === true)],
        ["Як інша виробнича компанія", titles.filter((title) => title.is_main !== true)],
      ];
      for (const [heading, items] of groups) {
        if (!items.length) {
          continue;
        }
        const group = element("section", "studio-page-group");
        group.append(element("h2", "", heading));
        const list = element("ul", "studio-page-titles");
        for (const title of items) {
          const name = titleName(title);
          const item = element("li", "");
          const anchor = link(titlePath(title.id), "", "studio-page-title");
          const poster = element("span", "studio-page-poster");
          const placeholder = () => {
            const empty = element("span", "studio-page-placeholder", Array.from(name)[0] || "");
            empty.setAttribute("aria-hidden", "true");
            return empty;
          };
          if (posterPath(title.poster_url)) {
            const image = element("img", "");
            image.src = title.poster_url;
            image.alt = "";
            image.loading = "lazy";
            image.addEventListener("error", () => image.replaceWith(placeholder()));
            poster.append(image);
          } else {
            poster.append(placeholder());
          }
          anchor.append(poster, element("span", "studio-page-name", name));
          item.append(anchor);
          list.append(item);
        }
        group.append(list);
        section.append(group);
      }
      return section;
    }
  }

  const api = { StudioPage };
  root.MvsStudioPage = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
