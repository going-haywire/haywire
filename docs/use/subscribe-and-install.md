---
status: current
doc_template: guide
scope: Installing libraries in the studio for a person — the Marketplace editor, the three-step install, adding an author's source, the channels of the curated catalogue, and updates
see-also:
  - ../guides/subscribing-to-marketplaces.md
  - ../haybale/marketplace/curated-marketplace.md
  - create-and-share.md
---

# Subscribe and install

Libraries bring nodes, and sometimes editors, into your studio. You install them from the
**Marketplace** editor; the lists in it come from the sources you subscribe to.

**Let your agent do it.** In an agent session opened in your project folder, ask:

> Install the Haywire library Image from the marketplace in my studio.

## 1. Install a library

1. In the icon bar on the far left, click **Marketplace** (a shop front).
2. Click **Refresh libraries** (the circular arrow in its header) to fetch what your sources
   offer now. The dialog lists the sources it will read (**Fetch**), then what it found
   (**Resolve**), then what would change (**Apply**); then **Done**. Only Refresh reaches the
   network, only when you click it, and it installs nothing.
3. The list has three sections: **REQUIRED**, what the studio needs; **ENABLED**, what you
   installed; **AVAILABLE**, what you can install. Each available row says where it comes
   from, as in *via going-haywire.github.io — v0.6.10*.
4. Click the download arrow on a row (**Install…**). The install takes three steps:
   - **Library:** the version and its **Source**. Installing runs that code on your computer,
     so install only from publishers you trust. Click **Check**.
   - **Resolve:** what installing would change in your project; *Resolved cleanly — nothing
     else changes* when nothing else moves. The check installs nothing. Click **Install**.
   - **Installed:** click **Done**.
5. The library moves to ENABLED, with no restart. Its nodes are in the node search, and an
   editor it brings has its icon in a bar: the Share library adds **Share** to the far left.

A row without the arrow needs another library first: click the row, and **Library Detail**
says which. **Don't offer this again**, on the first install step, hides that library from
the source that offered it.

On an ENABLED row, the pause button (**Disable**) switches a library off and the bin
(**Uninstall…**) removes it.

## 2. Add an author's source

An author shares a link to their `marketstall.toml`, the list of their libraries.

1. Click **+** (**Add source…**) in the Marketplace header.
2. Paste the link, as GitHub or GitLab shows the file or in its raw form, and click **Probe**.
3. *What it offers* lists their libraries: **Continue**. *Conflicts* says whether a library
   name collides with one you already get: **Subscribe**.
4. Click **Refresh now**, then **Done**. Their libraries are in AVAILABLE, marked
   *from <host>*, and install as in section 1.

The other accepted forms, and what to do when a name collides or a source is unreachable:
[Subscribing to marketplaces](../guides/subscribing-to-marketplaces.md).

## 3. What you follow

A new studio follows two sources: the framework's own libraries, and the stable channel of
the curated catalogue. The catalogue has three channels: **stable**, versions proven to work
together (the default); **latest**, the newest version of each; **edge**, whatever is newest
right now. To change channel, click **Edit marketplace file…** in the Marketplace header,
swap the url as the file's comments say, save, and refresh. Follow exactly one channel.

Being listed in the catalogue is not a security review: nobody reads the source
([Curated marketplace](../haybale/marketplace/curated-marketplace.md)).

## 4. Updates

Nothing updates by itself. After a refresh, a library with a newer version shows an arrow on
its row (**Update…**); click it to update.

Sharing a library of your own: [Create and share](create-and-share.md).
