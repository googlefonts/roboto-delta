Roboto Delta
===========

Fully parametric version of RobotoFlex made with avar2 data. (work in progress)


Table of contents
-----------------

- [File Size Comparison](#file-size-comparison)
- [Current folder structure](#current-folder-structure)
- [fonts](#Fonts-Folder)
  - [LGC Alpha](#lgc-alpha)
- [source](#Source-folder)
  - [Parametric avar2](#parametric-avar2)
  - [Measurements file](#measurements.json)
  - [Blends file](#blends.json)
  - [Fences file](#fences.json)
- [The designspace and variable font builder](#the-designspace-and-variable-font-builder)

File Size Comparison
------------------------

File | glyphs | bytes per glyph
--|--|--|
Roboto-Delta-blended-parametric-VF.ttf | 2,079 | 571  
RobotoFlex[...].ttf | 948 | 1,885.33


Current folder structure
------------------------

```
Roboto-Delta
├── docs/
├── fonts/
├── OFL.txt
├── source/
├── README.md
├── requirements.txt
├── tools/
```

<dl>
  <dt>Fonts</dt>
  <dd>This folder contains variable font binaries for testing, in subfolders for different stages of the project.</dd>
  <dt>Source</dt>
  <dd>This folder contains various source files used to design and build the variable fonts. Source files include UFO font sources, designspace files, Python scripts, as well as additional text files with data for glyph sets, glyph constructions, measurements, parametric blends, and fences.</dd>
  <dt>docs</dt>
  <dd>This folder is meant to contain font proof tests.
  </dd>
</dl>


Fonts Folder
----------------

The Fonts folder currently contains two subfolders which correspond to different development stages of the project.

```
fonts/
├── variable
│   ├── avar1
└── webfonts

    └── RobotoDelta[GRAD,XTSP,opsz,wdth,wght].woff2
```

<dl>
  <dt>Fonts/variable</dt>
  <dd>This folder contains the avar2 variable fonts</dd>
  <dt>Fonts/variable/avar1</dt>
  <dd>This folder contains avar1 versions of the variable fonts. They are needed for application such as Indesign that do not support avar2 yet</dt>
</dl>


Source folder
------------------

Just like the Fonts folder, the Sources folder contains subfolders which correspond to different stages of the project:

```
Source
├── Italic/
├── Roman/
└── TechAlpha/
```

<dl>
  <dt>TechAlpha</dt>
  <dd>Sources in the TechAlpha folder were derived from the original RobotoFlexavar1 parametric sources. A measurements file in JSON format is included, as well as the original extrema sources in a subfolder. <em>With the exception of the `extrema` sources and the measurements file (which are used in the initial blends calculation, see below), all other files are no longer useful and can probably be archived in a branch.</em></dd>
</dl>


## Tools folder

A selection of production scripts which are worth mentioning:

<dl>
  <dt>glyphConstruction folder</dt>
  <dd>Contains all the glyphconstruction recipes by script</dd>
  <dt>copyGlyphsToSources.py</dt>
  <dd>Copy base glyphs from the default to the parametric sources.</dd>
  <dt>fixGlyphs.py</dt>
  <dd>Used make miscellaneous fixes needed glyphs on all the defined sources.</dd>
  <dt>getRecipe.py</dt>
  <dd>Used to get the current glyph construction recipes, without anchors.</dd>
</dl>

<dl>
  <dt><a href='http://github.com/googlefonts/roboto-flex-avar2/blob/main/Source/tools/mark-components.py'>mark-components.py</a></dt>
  <dd>Mark glyphs in the current font containing components with different colors depending on their components' nesting level.</dd>
</dl>

The designspace and variable font builder
-----------------------------------------

The different Variable Fonts are built by a single `build-Roboto-Delta.sh` shell script.

First make virtualenv.

```
virtualenv tools/roboto-delta-env
```

Then install dependencies.

```
source tools/roboto-delta-env/bin/activate
pip install -r requirements.txt
deactivate
```

Finally build.

```
gftools builder sources/config.yaml
```