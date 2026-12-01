% LOCAL STAND-IN for the course's cmu.cls, used only to render a preview on this laptop.
% It is NOT the real template: page breaks and lengths in the real class will differ somewhat.
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{cmu}[2026/11/18 local stand-in]
\LoadClassWithOptions{article}
\RequirePackage[letterpaper,margin=1in]{geometry}
\RequirePackage[dvipsnames]{xcolor}
\RequirePackage{hyperref}
\RequirePackage{authblk}
\newcommand{\correspondingauthor}[1]{}
\newcommand{\reportnumber}[1]{}
% The real class takes the abstract in the preamble and prints it in \maketitle.
\RequirePackage{environ}
\RenewEnviron{abstract}{\global\let\cmu@abstract\BODY}
\let\cmu@maketitle\maketitle
\renewcommand{\maketitle}{\cmu@maketitle\ifdefined\cmu@abstract
  \begin{center}\begin{minipage}{0.9\linewidth}\small\textbf{Abstract.} \cmu@abstract\end{minipage}\end{center}\fi}
