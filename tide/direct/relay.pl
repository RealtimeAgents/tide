# perl -e THIS SECONDS PEER TARGET: gives PEER, a guest of this Mac, what another serves at TARGET
# (address:port), which guests cannot reach by themselves. Prints its address, a free port of the Mac on
# the network of the guests, where it takes nobody else. Ends with its input, or after SECONDS (0: never).
use strict;
use IO::Select;
use IO::Socket::INET;
use Socket qw(IPPROTO_TCP TCP_NODELAY);
my ($seconds, $peer, $target) = @ARGV;
my $here = IO::Socket::INET->new(Proto => 'udp', PeerAddr => $peer, PeerPort => 9)->sockhost;
my $door = IO::Socket::INET->new(LocalAddr => $here, Listen => 64) or die "No port at $here: $!\n";
setpgrp;
$SIG{CHLD} = 'IGNORE';
$SIG{ALRM} = \&end;
alarm $seconds;
$| = 1;
print "http://$here:", $door->sockport, "\n";
my $waits = IO::Select->new($door, \*STDIN);
while (1) {
    for my $ready ($waits->can_read) {
        end() if $ready != $door and !sysread($ready, my $said, 1024);
        next if $ready != $door;
        my $from = $door->accept or next;
        next if $from->peerhost ne $peer or fork;
        carry($from, IO::Socket::INET->new(PeerAddr => $target, Timeout => 5));
        exit;
    }
}

sub carry {  # a connection, both ways, until one side ends it
    my @ends = @_;
    return if !$ends[1];
    setsockopt $_, IPPROTO_TCP, TCP_NODELAY, 1 for @ends;
    my $both = IO::Select->new(@ends);
    while (my @ready = $both->can_read) {
        for my $end (@ready) {
            my $size = sysread $end, my $data, 262144 or return;
            my $other = $ends[$end == $ends[0]];
            for (my $sent = 0; $sent < $size;) {
                $sent += syswrite($other, $data, $size - $sent, $sent) || return;
            }
        }
    }
}

sub end {  # with every connection
    $SIG{TERM} = 'IGNORE';
    kill TERM => -$$;
    exit;
}
