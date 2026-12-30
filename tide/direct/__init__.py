"""Tests of finished agent products, which look at a desktop and act on it by themselves.

An agent that connects to tide's interface is shown the screen by tide, which also performs its
actions (tide/interface). A product such as a Mac application that takes over the desktop does both
itself, so here tide only plays the user: it starts a machine from a prepared image, sets up the
desktop the task describes, says the task's sentences one after another, watches in the screen's
programs whether each is done, and deletes the machine. Results form a group of their own.

A task, a product and an application are folders (tasks/folder.py, product.py, software.py);
docs/direct.md shows how to write one. course.py is an episode from its desktop to its results
(records.py), for whoever plays (player.py) on whatever machine (guest.py): there talk.py speaks and
tasks/conversation.py judges. mac_guest.py is a machine on a Mac (mac.py) and image.py what it is cloned from;
desktop.py sets its scene and recording.py films it. sandbox.py is tide's Linux sandbox, and windows/ a virtual
machine with Windows on this computer. harbor.py makes a Harbor trial of an episode, and job.py is the
``tide run`` command with a product.
"""
